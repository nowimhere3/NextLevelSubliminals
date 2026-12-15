# Overnight production · Build 5

## Start and recover a recording

Run `python -B -m studio` at the repository root, then open [Studio](http://127.0.0.1:8848/). Use **Output** to check the duration, format, stems and available disk. Start with a short preview. Listen to the dry reference and read the disclosure for any speech mix.

* From 30 minutes through 8 hours, the engine automatically keeps unfinished work. Select **Pause** and wait for confirmation before shutting down. A codec, hash or analysis operation may finish first. Reopen the studio and use **Output → Unfinished recordings → Resume**. Only **Discard** removes a paused job. A lock protects active work.
* For CLI use, save the recipe under `private/`. After an interruption, repeat the exact render command from the same checkout. The same output name identifies saved work. Choose a fresh name to make a different mix.
* Keep inputs, approved text, recordings, voice cache, models, NumPy, FFmpeg binaries and engine files unchanged until completion. If a fingerprint fails, restore the original environment or choose a new output name. Leave `renders/.work/` private. Do not move or edit its files. After a restart, an uncommitted segment, a global measurement pass or an unfinished output file can run again.
* The server checks the version of the Python files before starting new jobs. Launching on the usual port reuses a matching studio or warns about a conflict. Finish or pause before stopping a server. On a shared drive, use only a filesystem supporting local locks, atomic rename and files larger than 4 GiB.

Example for a machine with the approved field assets, from the project root, with a fresh destination each time except when resuming

```sh
python -B -m nls plan presets/heart.json --duration 3600 --no-stems --output RiverHour01
python -B -m nls render presets/heart.json --duration 3600 --no-stems --output RiverHour01
```

To enable evolving field recordings from the CLI, copy a schema 2 recipe to `private/` and set `"nature_evolve": true`. Studio enables it by default for long recordings. Without the field, existing CLI scenes retain the earlier loop behavior. Nature's Advanced settings can turn variation off. The engine selects seeded regions and uses correlation-aware overlaps. The available field recordings are finite and some source details will recur. Scores use their original timelines and evolving voicings throughout. There is no short mixed master on repeat.

## What the engine retains

`nls/render.py` selects `nls/longform.py` for long schema 2 jobs. Each segment spans 55 blocks of 262,144 frames (about five minutes) except for the exact final remainder. The score uses absolute frame positions. The room advances in order and saves its tail across boundaries. Uncommitted data is replaced on resume. Segment hashes allow work to be checked before reuse. The engine revalidates approved assets and speech and compares recipe, source, NumPy and tool fingerprints. A completed directory appears only after export, full readback and provenance creation.

Memory for audio scales with blocks, workers, source regions and concurrent voices. Scheduling metadata scales with the number of placements, capped at 100,000 across all layers. Control score parallelism with `NLS_WORKERS` (1–16, default up to 4). One worker minimizes parallel memory use. Stereo float32 scratch consumes 384,000 bytes per second per full bus. Without stems, each completed bed segment replaces the need for its dry score. With stems, allow space for both. Noise is generated on demand. Speech tracks and the combined master are composed from the bed and scheduled takes while streaming.

At 48 kHz an eight-hour 24-bit stereo WAV holds 8,294,400,000 audio bytes plus headers. Large WAV uses RF64. Prefer FLAC for browser playback. The space check budgets PCM-sized output with extra headroom for FLAC, scratch, decoded field regions, imported audio and a margin. Compression, new takes and other processes can change actual free space. The estimate does not reserve disk against other jobs.

**Review the finished folder** under `renders/<name>/`. Compare `Job.json`, `Provenance.json`, `Verification.json` and the master. Long speech jobs keep dry references and a gzip file of UTF-8 JSON lines, one entry per placement, including integer frame boundaries, local ratios, overlap trim and band review flags. Loop mode schedules complete passes before the closing fade. Masked calibration uses local background energy before overlap trims. Band flags warrant listening checks. Technical verification cannot establish intelligibility for every listener.

The decoded master is checked against the expected signal, with frame count, loudness, true peak, mono and stereo measurements. Continuity reports include minute RMS, interior seconds below −80 dBFS peak (excluding fades), and the largest join step relative to the local 99.9th percentile of adjacent-sample changes within 100 ms either side. A high ratio warrants inspection. Those checks do not replace auditioning.

## Linux handoff for Dot

These are setup and verification instructions. The production measurements in this handoff were made on Windows. Linux compatibility and commercial rights remain unverified.

1. Use a private Linux checkout, Python 3.12+ with venv and pip, NumPy, FFmpeg and FFprobe. Use a native local filesystem with enough room for the storage check. On Debian-family hosts with a suitable Python version the system packages are typically `python3 python3-venv python3-pip ffmpeg`. Use matching CPU wheels for the optional speech runtime.
2. Use PATH or set absolute paths in `NLS_FFMPEG` and `NLS_FFPROBE`. Windows requires the hashes in `nls/media.py`. On Linux use trusted local binaries and record their versions and hashes. The renderer checks amix, afade, highpass, lowpass, aresample, volume, anoisesrc, loudnorm, ebur128, pan and join. Verify FLAC, 24-bit PCM and RF64 support. Flite SLT is needed for the legacy pilot and full regression suite.
3. Recreate the Python environments on Linux. For neural voices, `tts/setup.py` creates a separate environment under `private/tts/venv` and checks model archive hashes. Initial installation needs access to the pinned wheels and verified model archives or a prepared offline cache. Keep the approved voice cache for repeatability. Review [voice terms](tts/LICENSES.md) separately.
4. Restore only approved private inputs, including `private/nature/assets.json` and its exact files for the field presets. Respect case-sensitive paths. Do not copy Windows virtual environments or resume Windows checkpoints on Linux.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install numpy
python -B tts/setup.py --keep-downloads
python -B -m unittest discover -s tests -v
python -B -m studio
```

For a first smoke test with no field recordings or speech, create `private/smoke.json` with a fresh output name

```json
{"schema":2,"name":"Local smoke","output":"Smoke01","duration_s":15,"seed":42,
 "format":"flac","scores":[],"nature":[{"asset":"droplets"}],"stems":false}
```

Run `python -B -m nls render private/smoke.json`. Check 720,000 frames, stereo, 24 bits and the verification result. Then test a prepared field preset, Kokoro and Piper, pause and resume, and compare against an uninterrupted run on that host before relying on overnight production. Keep loopback private. No remote endpoint is needed for rendering.
