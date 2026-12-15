"""Long-form production: identical sound, safe interruption and honest limits.

Short segments let a minute of audio cross many joins, so these run quickly.
"""

import gzip
import json
import multiprocessing
import os
import shutil
import tempfile
import unittest
from collections import namedtuple
from pathlib import Path
from unittest.mock import patch

from nls import longform
from nls.blocks import BLOCK
from nls.job import ROOT, digest
from nls.pitch import RATE
from nls.progress import observer
from nls.render import render
from nls.scene import load_scene
from studio import library, recipes

LINES = "The window is open today.\nA blue cup sits on the table.\n"
FLITE = {"provider": "flite", "voice": "slt", "rights_id": "flite-slt-internal"}


class Stop(Exception):
    pass


class Long(unittest.TestCase):
    def setUp(self):
        (ROOT/"private").mkdir(exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=ROOT/"private")
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        for target, value in (("nls.scene.destination_for", lambda name: self.path/name),
                              ("nls.longform.SEGMENT_BLOCKS", 3), ("nls.longform.SEGMENT", 3*BLOCK)):
            patcher = (patch(target, side_effect=value) if callable(value) else patch(target, value))
            patcher.start()
            self.addCleanup(patcher.stop)
        (self.path/"lines.txt").write_bytes(LINES.encode())

    def scene(self, name, **change):
        cfg = json.loads((ROOT/"presets/heart.json").read_text())
        speech = dict(folder=self.path.relative_to(ROOT).as_posix(), transcript="lines.txt",
                      approved_sha256=digest(LINES.encode()), voice=FLITE, loop=True, start_s=5)
        cfg.update(output=name, duration_s=50, format="flac", stems=True, nature=[{"asset": "droplets"},
                   {"asset": "pink", "gain_db": -20}],
                   frequencies=[{"type": "binaural", "carrier_hz": 180, "difference_hz": 6, "gain_db": -30}],
                   content=speech, layers=[dict(speech, mode="audible", pan=.5, start_s=6)])
        cfg.update(change)
        return load_scene(cfg)

    def facts(self, name):
        folder = self.path/name
        qa = json.loads((folder/"Verification.json").read_text(encoding="utf-8"))
        schedule = gzip.decompress((folder/"Schedule.jsonl.gz").read_bytes())
        return (qa["master"]["pcm_sha256"], {k: v["pcm_sha256"] for k, v in qa["stems"].items()},
                schedule, qa["gain_db"])

    def interrupt(self, job, stage, nth=1):
        seen = [0]

        def watch(name=None, done=0, total=0):
            if name == stage:
                seen[0] += 1
                if seen[0] == nth:
                    raise Stop()
        token = observer.set(watch)
        try:
            with self.assertRaises(Stop):
                render(job, long=True)
        finally:
            observer.reset(token)
        self.assertFalse(job.destination.exists(), "an unfinished recording was published")

    def test_same_samples_as_the_standard_engine(self):
        standard = render(self.scene("standard"), long=False)
        long = render(self.scene("long"), long=True)
        self.assertEqual(long["master"]["pcm_sha256"], standard["master"]["pcm_sha256"])
        self.assertEqual(long["stems"].keys(), standard["stems"].keys())
        for name in long["stems"]:
            self.assertEqual(long["stems"][name]["pcm_sha256"], standard["stems"][name]["pcm_sha256"], name)
        self.assertEqual(long["master"]["frames"], 50*RATE)
        self.assertEqual(long["speech"]["occurrences"], len(standard["speech"]["schedule"]))
        self.assertGreater(long["continuity"]["joins_checked"], 1)
        self.assertEqual(long["continuity"]["silent_seconds"], [])
        self.assertFalse((self.path/".work"/"long").exists())
        with patch("studio.library.lookup", return_value=(self.path/"long", {"speech": True})):
            self.assertNotIn("folder", str(library.details("x")["recipe"]))

    def test_resume_after_every_stage_is_identical(self):
        render(self.scene("plain"), long=True)
        for stage, nth in (("Playing the score", 3), ("Matching layer levels", 4),
                           ("Mixing the background", 3), ("Measuring speech", 3),
                           ("Measuring loudness and peak", 2), ("Encoding Master", 2),
                           ("Checking Master", 2), ("Encoding Speech", 2), ("Finalizing", 1)):
            with self.subTest(stage):
                self.interrupt(self.scene("resumed"), stage, nth)
        pending = longform.saved(self.path)
        self.assertEqual([x["name"] for x in pending], ["resumed"])
        self.assertFalse(pending[0]["running"])
        self.assertGreater(pending[0]["progress"], .9)
        qa = render(longform.saved_job(self.path, "resumed"))
        self.assertGreater(qa["long_form"]["sessions"], 8)
        a, b = self.facts("plain"), self.facts("resumed")
        self.assertEqual(a[:2], b[:2])
        self.assertEqual(a[2:], b[2:])
        self.assertEqual(longform.saved(self.path), [])

    def test_damaged_saved_work_is_rebuilt_not_trusted(self):
        render(self.scene("plain"), long=True)
        self.interrupt(self.scene("damaged"), "Matching layer levels")
        first = self.path/".work"/"damaged"/"dry"/"00001.f32"
        data = bytearray(first.read_bytes())
        data[1000:1400] = bytes(400)
        first.write_bytes(data)
        render(self.scene("damaged"), long=True)
        self.assertEqual(self.facts("plain")[:2], self.facts("damaged")[:2])

    def test_changed_settings_or_scripts_refuse_to_resume(self):
        self.interrupt(self.scene("changed"), "Mixing the background", 2)
        with self.assertRaisesRegex(ValueError, "recipe or settings"):
            render(self.scene("changed", seed=7), long=True)
        (self.path/"lines.txt").write_bytes(b"A different line.\n")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            longform.saved_job(self.path, "changed")
        with patch("nls.longform.file_hash", return_value="0"*64):
            (self.path/"lines.txt").write_bytes(LINES.encode())
            with self.assertRaisesRegex(ValueError, "engine code"):
                render(self.scene("changed"), long=True)
        longform.discard(self.path, "changed")
        self.assertEqual(longform.saved(self.path), [])
        with self.assertRaisesRegex(ValueError, "Unknown saved render"):
            longform.discard(self.path, "../changed")

    def test_one_process_owns_a_recording(self):
        self.interrupt(self.scene("owned"), "Matching layer levels")
        with longform.Lock(self.path/".work"/"owned"):
            self.assertTrue(longform.saved(self.path)[0]["running"])
            with self.assertRaisesRegex(ValueError, "another process"):
                render(self.scene("owned"), long=True)
            with self.assertRaisesRegex(ValueError, "being rendered"):
                longform.discard(self.path, "owned")

    def test_a_failed_worker_leaves_resumable_work(self):
        def kill(name=None, done=0, total=0):
            if name == "Playing the score":
                for child in multiprocessing.active_children():
                    child.kill()
        with patch.dict(os.environ, {"NLS_WORKERS": "2"}):
            token = observer.set(kill)
            try:
                with self.assertRaisesRegex(ValueError, "worker stopped"):
                    render(self.scene("worker"), long=True)
            finally:
                observer.reset(token)
            qa = render(self.scene("worker"), long=True)
        self.assertEqual(qa["long_form"]["sessions"], 2)
        self.assertEqual(qa["technical_result"], "pass")

    def test_too_little_disk_is_refused_before_any_work(self):
        usage = namedtuple("usage", "total used free")
        with patch("shutil.disk_usage", return_value=usage(10**12, 10**12, 5*10**8)):
            with self.assertRaisesRegex(ValueError, "Not enough disk space"):
                render(self.scene("full"), long=True)
        self.assertFalse((self.path/".work"/"full").exists())

    def test_long_recordings_use_the_resumable_producer(self):
        with patch("nls.longform.render", return_value="long") as producer:
            self.assertEqual(render(self.scene("auto", duration_s=1800)), "long")
            self.assertEqual(producer.call_count, 1)

    def test_checkpoint_cannot_redirect_or_replace_an_existing_output(self):
        out = self.path/"original"
        work = longform.workspace(out)
        work.mkdir(parents=True)
        state = work/longform.STATE
        longform.save_json(state, {"name": "original", "config": {"output": "other"}})
        with self.assertRaisesRegex(ValueError, "destination mismatch"):
            longform.saved_job(self.path, "original")
        out.mkdir()
        old = out/"preserved"
        old.write_bytes(b"existing")
        self.assertEqual(longform.saved(self.path), [])
        self.assertTrue(state.exists())
        self.assertEqual(old.read_bytes(), b"existing")

    def test_cli_limit_and_read_across_segment_boundary(self):
        with self.assertRaisesRegex(ValueError, "duration_s"):
            self.scene("overflow", duration_s=28801)
        import numpy as np
        with patch.object(longform, "SEGMENT", 4):
            bed = longform.Bed(self.path, 7)
            signal = np.arange(14, dtype="<f4").reshape(-1, 2)
            longform.commit(bed.path(0), [signal[:4]])
            longform.commit(bed.path(1), [signal[4:]])
            np.testing.assert_array_equal(bed.read(2, 5), signal[2:])


class Variation(unittest.TestCase):
    def test_short_recordings_stop_repeating_on_a_fixed_period(self):
        from nls.nature import plan_cycles
        cycles = plan_cycles(60*RATE, 4*RATE, 3600*RATE, 531, 0)
        self.assertEqual(cycles, plan_cycles(60*RATE, 4*RATE, 3600*RATE, 531, 0))
        self.assertEqual(cycles[0], (0, 0, 60*RATE))
        for (start, offset, length), following in zip(cycles, cycles[1:]):
            self.assertEqual(following[0], start+length-4*RATE)
            self.assertTrue(0 <= offset and offset+length <= 60*RATE and length >= 30*RATE)
        self.assertGreaterEqual(cycles[-1][0]+cycles[-1][2], 3600*RATE)
        self.assertGreater(len({length for _, _, length in cycles}), len(cycles)//2)


class Studio(unittest.TestCase):
    def setUp(self):
        self.s = recipes.defaults("heart")
        self.s.update(voice="flite")

    def test_eight_hours_is_the_limit_and_only_long_work_varies(self):
        compile_ = lambda **change: recipes.compile_job(self.s | change, "studio-long-test").config
        for seconds in (1800, 3600, 7200, 14400, 28800):
            self.assertIs(compile_(duration=seconds)["nature_evolve"], True)
        self.assertNotIn("nature_evolve", compile_(duration=300))
        self.assertNotIn("nature_evolve", compile_(duration=3600, evolve=False))
        with self.assertRaisesRegex(ValueError, "Duration"):
            compile_(duration=28801)

    def test_storage_estimate_names_wav_beyond_four_gigabytes(self):
        eight = recipes.storage(self.s | {"duration": 28800, "format": "wav", "stems": False})
        self.assertTrue(eight["rf64"] and eight["long"])
        self.assertEqual(eight["output"], 28800*288000)
        flac = recipes.storage(self.s | {"duration": 28800, "format": "flac", "stems": False})
        self.assertFalse(flac["rf64"])
        self.assertLess(flac["required"], 30e9)
        self.assertFalse(recipes.storage(self.s | {"duration": 60})["long"])

    def test_older_settings_gain_variation_only_for_long_renders(self):
        old = {k: v for k, v in self.s.items() if k != "evolve"}
        self.assertIs(recipes.upgrade(old)["evolve"], True)
        self.assertNotIn("nature_evolve", recipes.compile_job(old, "studio-old-test").config)

    def test_stale_server_rejects_new_jobs_and_timing_history_is_bounded(self):
        from studio import __main__ as app
        queue = app.Queue()
        with patch.object(app, "code_version", return_value="different"):
            with self.assertRaisesRegex(ValueError, "Restart Studio"):
                queue.start({"settings": self.s})
        self.assertEqual(queue.current()["status"], "idle")
        eta = app.Remaining()
        self.assertIsNone(eta.update(0, 0))
        for i in range(1, 721):
            remaining = eta.update(i/1000, i)
        self.assertLessEqual(len(eta.samples), 241)
        self.assertAlmostEqual(remaining, 280)

    def test_tool_override_checks_path_and_platform_policy(self):
        import sys
        from nls import media
        with patch.dict(os.environ, NLS_FFPROBE=sys.executable):
            with patch.object(media.sys, "platform", "linux"):
                path, sha = media.find_tool("ffprobe")
                self.assertEqual(Path(path), Path(sys.executable).resolve())
                self.assertEqual(sha, media.file_hash(Path(path)))
            with patch.object(media.sys, "platform", "win32"):
                with self.assertRaisesRegex(ValueError, "unverified"):
                    media.find_tool("ffprobe")
        with patch.dict(os.environ, NLS_FFPROBE=str(ROOT/"missing-ffprobe")):
            with self.assertRaisesRegex(ValueError, "Missing"):
                media.find_tool("ffprobe")

    def test_a_second_studio_cannot_share_the_port(self):
        from studio import __main__ as app
        import threading
        first = app.Server(("127.0.0.1", 0), app.Handler)
        thread = threading.Thread(target=first.serve_forever)
        thread.start()
        try:
            port = first.server_port
            with self.assertRaises(OSError):
                app.Server(("127.0.0.1", port), app.Handler)
            self.assertEqual(app.running(f"http://127.0.0.1:{port}/"), app.BUILD)
        finally:
            first.shutdown()
            thread.join()
            first.server_close()


if __name__ == "__main__":
    unittest.main()
