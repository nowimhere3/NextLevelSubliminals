"""Studio integration tests. No external network or private scripts are needed."""
from http.client import HTTPConnection
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from nls.job import ROOT
from nls.render import render
from nls.progress import observer
from studio import recipes, library
from studio.__main__ import Handler, ThreadingHTTPServer, Cancelled, Queue


class RecipeTests(unittest.TestCase):
    def setUp(self):
        (ROOT/"private").mkdir(exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=ROOT/"private")
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        folders = patch("studio.recipes.folder", side_effect=lambda section, key=None:
                        self.path/section/(key or ""))
        folders.start()
        self.addCleanup(folders.stop)
        self.s = recipes.defaults("heart")
        self.s["nature"] = []
        self.out = self.path.name

    def test_controls_and_preset_roundtrip(self):
        self.s.update(pad="drone", strike="bronze", a4=440, format="flac", duration=40)
        self.s["gain"]["resonance"] = -3.5
        self.s["gain"]["instrument"] = -7
        key = recipes.save(self.s)["id"]
        self.assertEqual(recipes.load_saved(key), self.s)
        job = recipes.compile_job(self.s, self.out)
        self.assertEqual(job.config["format"], "flac")
        score = job.config["scores"][0]
        self.assertEqual(score["instruments"]["bronze"]["gain_db"], -3.5)
        self.assertTrue(all(x[0] == "drone" for x in score["pads"]))
        self.assertEqual(job.config["music_gain_db"], -3.5)
        self.assertNotEqual(recipes.save(self.s)["id"], key)
        self.assertNotEqual(recipes.factory("heart")["format"], "flac")

    def test_preview_ramp_truncates_without_speedup(self):
        self.s.update(mode="binaural", carrier=180, endCarrier=220, sweep=True,
                      beat=8, endBeat=4, start=5, hold=5, ramp=20, format="flac")
        cfg = recipes.compile_job(self.s, self.out, 15).config
        self.assertEqual(cfg["duration_s"], 15)
        self.assertEqual(cfg["format"], "wav")
        layer = cfg["frequencies"][0]
        self.assertEqual(layer["carrier_hz"], [[0, 180], [5, 180], [10, 190]])
        self.assertEqual(layer["difference_hz"][-1], [10, 7])

    def test_mute_solo_and_bounds(self):
        self.s.update(noise="brown", mute=["resonance"], solo=["instrument"])
        cfg = recipes.compile_job(self.s, self.out).config
        self.assertEqual(cfg["nature"], [])
        self.assertEqual(cfg["scores"][0]["pads"], [])
        for change in (dict(duration=28801), dict(solo=["speech"]), dict(format="mp3"),
                       dict(base="../private/pilot"), dict(content={"folder":"private"})):
            with self.assertRaises(ValueError):
                recipes.compile_job(self.s | change, self.out)

    def test_exact_script_and_approval_invalidation(self):
        text = "\ufeffOne.\r\n\r\nTwo.\r\n"
        self.s["script"] = recipes.approve(text)["id"]
        job = recipes.compile_job(self.s, self.out)
        self.assertEqual(job.transcript, text.encode())
        (self.path/"scripts"/self.s["script"]/"script.txt").write_bytes(b"Two.")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            recipes.compile_job(self.s, self.out)

    def test_cancel_cleanup(self):
        q = Queue()
        q.state = dict(status="running", id="own", cancelled=False, stage="Starting")
        q.cancel("own")
        token = observer.set(q.step)
        self.addCleanup(observer.reset, token)
        with patch("nls.scene.destination_for", return_value=self.path/"result"):
            with self.assertRaises(Cancelled):
                render(recipes.compile_job(self.s, self.out, 10))
        self.assertEqual(list(self.path.iterdir()), [])


class ServerTests(unittest.TestCase):
    def test_ranges(self):
        self.assertEqual(library.byte_range(None, 100), (0, 99))
        self.assertEqual(library.byte_range("bytes=21-", 100), (21, 99))
        self.assertEqual(library.byte_range("bytes=-20", 100), (80, 99))
        self.assertEqual(library.byte_range("bytes=5-150", 100), (5, 99))
        for bad in ["bytes=300-", "bytes=-", "bytes=12-8", "bytes=1-2,6-7"]:
            with self.assertRaises(ValueError):
                library.byte_range(bad, 100)

    def test_loopback_boundary_and_recipe_metadata(self):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        def request(path, headers=None, data=None):
            client = HTTPConnection(*srv.server_address, timeout=5)
            try:
                client.request("GET" if data is None else "POST", path,
                               json.dumps(data) if data is not None else None, headers or {})
                result = client.getresponse()
                return result.status, result.read()
            finally:
                client.close()
        self.assertEqual(request("/")[0], 200)
        self.assertEqual(request("/api/catalog", {"Host": "studio.example"})[0], 403)
        self.assertEqual(request("/api/library", {"Sec-Fetch-Site": "cross-site"})[0], 403)
        self.assertEqual(request("/private/pilot.txt")[0], 404)
        self.assertEqual(request("/api/render", {}, {})[0], 403)
        self.assertEqual(request("/audio?id=other&track=../private/pilot.txt")[0], 400)
        headers = {"Origin": f"http://127.0.0.1:{srv.server_port}", "X-Studio": "local",
                   "Content-Type": "application/json"}
        status, body = request("/api/resolve", headers, recipes.defaults("third-eye"))
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["hz"], 108)
