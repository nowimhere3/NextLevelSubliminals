# NextLevelSubliminals

An offline Windows studio for native 48 kHz soundscapes and optional approved speech. All output is for internal review.

## Build 3 · NextLevel Studio

Double-click **[NextLevel Studio.cmd](<NextLevel Studio.cmd>)** in the project folder. It starts the local server and opens the default browser. For Sideline, start the server in Terminal from this Game and open [http://127.0.0.1:8848/](http://127.0.0.1:8848/) in Preview. If Preview cannot reach Windows loopback, use Chrome or Edge on this computer.

```powershell
python -B -m studio
```

Leave the server running while you work. Ctrl+C in its terminal stops it. Add `--open` to launch the browser or `--port 8850` to use a different free port. The studio uses the same Python, NumPy, verified FFmpeg binaries and approved local assets as Build 2. No Node server, cloud credentials or frontend build is needed.

1. Choose a chakra. The player loads its available factory master. Edit **Music**, **Nature**, **Frequencies** or **Affirmations**. Use **M** to mute or **S** to isolate enabled layers.
2. Select 10, 15, 30 or 60 seconds beside **Preview**. Preview renders the opening, capped at the output duration. The player stays on the previous recording until a new file is ready. Use the waveform to seek and the menu below the recording name to choose a stem.
3. **Save preset** creates a new local copy. Reopen it in **Presets**. A saved preset binds any approved script. Edits invalidate text approval. Unapproved drafts are excluded and will be lost on refresh.
4. Choose 2 seconds to 8 hours, 24-bit WAV or FLAC and optional stems. Select **Render audio**. Find the recording in **Library**, inspect its recipe or open its folder. Previews also stay on disk. The folder button beside the speaker opens the currently loaded render.

The [studio guide](STUDIO.md) covers audio controls, privacy and limitations. [Desktop screenshot](renders/Build3/Studio.png) · [Presets](renders/Build3/Presets.png) · [Library](renders/Build3/Library.png)

## Build 5 · Overnight production

Recordings of 30 minutes or longer save checkpoints automatically. Use **Output → Pause** and wait for the saved recording to appear. Reopen the studio and select **Resume** under **Unfinished recordings**. After an interruption at the command line, repeat the same command with the same output name. Completed folders are protected.

For overnight listening choose FLAC. An eight-hour stereo 24-bit WAV needs 8.29 GB for the audio alone and uses RF64, which some players cannot open. Check the free space shown in Output before starting. See [overnight operation, recovery and Linux setup for Dot](OVERNIGHT.md).

## Build 4 · Voices and affirmations

The studio adds offline neural voices (Kokoro and Piper), audible and whisper-style modes, named collections and up to four voice layers. Flite remains the fallback and everything from Build 3 still works without the extra download.

```powershell
python -B tts/setup.py          # once; about 530 MB of verified downloads
python -B -m studio
```

See the [studio guide](STUDIO.md#speech) and the [voice licensing record](tts/LICENSES.md).

### Voices on another computer

Synthesis needs only the `tts/` folder, Python 3.12 or newer and one download:

```bash
python3 tts/setup.py
private/tts/venv/bin/python -I tts/worker.py --say kokoro-af_heart "A neutral test sentence." test.wav
```

(On Windows the interpreter is `private\tts\venv\Scripts\python.exe`.) Copy `private/tts/downloads` from a machine that ran `tts/setup.py --keep-downloads` to reuse the model archives. The installer also needs matching Python wheels. Copy `private/tts/cache` to reuse the exact same takes.

The renderer checks pinned Windows binaries. On other systems it records the executable hashes and checks available filters. Linux execution remains unverified.

## Build 2 quick start

Use the project root in PowerShell. The tested stack is Python 3.14.2, NumPy 2.5.4 and Gyan FFmpeg/FFprobe 9.0.2 full on PATH. The renderer checks the binary hashes in `nls/media.py`. Revalidate the fixtures before updating either pin.

The [listening guide](renders/Build2/Listening/Listening%20guide.txt) and [masters](renders/Build2/Listening/) are local. Start with 01 and 04. Only 12 contains added speech. Read its [disclosure](renders/Build2/Stems/Listener%20disclosure.txt) first. [Isolated layers](renders/Build2/Stems/) and [verification results](renders/Build2/QA/Summary.json) sit beside the listening folder.

| Recipe | Sound | Nature below music |
| --- | --- | ---: |
| [Root Chakra - C](presets/root.json) | Understory · low pads, bronze and wind | 8 LU |
| [Sacral Chakra - D](presets/sacral.json) | Amber Current · felt and glass over moving water | 6.5 LU |
| [Solar Plexus Chakra - E](presets/solar-plexus.json) | Sunlit Stone · bell and soft chime | 11 LU |
| [Heart Chakra - F](presets/heart.json) | River Glass · glass and felt over two streams | 3.2 LU |
| [Throat Chakra - G](presets/throat.json) | Open Air · open voicings, wind and chimes | 9.6 LU |
| [Third Eye Chakra - A](presets/third-eye.json) | Blue Hour · sustained 432 Hz voice and wind | 15 LU |
| [Crown Chakra - B](presets/crown.json) | Porcelain Sky · glass and bronze above distant water | 14 LU |

These are input loudness offsets before common fades and mastering. All seven have no added speech, noise generator or beat layer. Compare Returning [without](presets/hybrid.json) and [with](presets/hybrid-pair.json) its independent stereo pair.

```powershell
python -m nls plan presets/heart.json --output RiverPreview
python -m nls render presets/heart.json --output RiverPreview
python -m nls render presets/heart.json --duration 1800 --output RiverLong
python -m nls render presets/root.json --duration 1800 --output UnderstoryLong
python -m nls render private/compatibility.json --output NeutralCheck
python -m unittest discover -s tests -v
```

Choose an unused output name for each render. `plan` validates inputs and prints the destination and any transcript. Rendering checks disk space and tools, writes a temporary folder, then promotes verified output to `renders/<name>/`. Open `Master.wav` or `Master.flac`. Add `--no-stems` to omit optional background stems. To repeat the nine short backgrounds together, use a fresh suffix each time.

```powershell
foreach ($scene in 'root','sacral','solar-plexus','heart','throat','third-eye','crown','hybrid','hybrid-pair') {
    python -m nls render "presets/$scene.json" --output "$scene-review02"
    if ($LASTEXITCODE -ne 0) { throw "Render failed for $scene" }
}
```

See [engine architecture and recipe controls](ARCHITECTURE.md) for custom tuning, joins, journeys, masking checks and source records. Private inputs, listening copies and generated files stay out of Git. On another machine restore the approved `private/nature/` folder including its ledger before running the field presets. Restore `private/compatibility.json` and its approved transcript only for the internal speech check. A music-only job can set `nature` to `[]` with no field assets.

## Build 1 pilot

Build 1 renders an internal 60-second listening copy on Windows. It places each approved line once under independently seeded stereo pink noise. Lines begin after a 50 ms opening fade, with a half-second gap between lines. The bed continues to the closing fade.

```powershell
python -m nls plan private/pilot.json --output Take02
python -m nls render private/pilot.json --output Take02
python -m unittest discover -s tests -v
```

Choose a fresh output name each time. Open `renders/Take02/Listener disclosure.txt`, then audition `Dry speech.wav` and `Master.wav` at low volume. The reference is louder than the masked speech. `Masked speech.wav` and `Background.wav` are full-length isolated layers at master gain. The folder also holds the original takes, transcript, schedule, checksums and verification results. Technical checks leave listening approval to the reviewer.

## Private job files

The local pilot uses `private/pilot.json` and `private/pilot.txt`. Both `private/` and `renders/` are Git-ignored. For a new checkout, create the JSON below and supply a UTF-8 text file with one phrase per nonblank line. Flite SLT accepts plain English with basic punctuation. Spell out numbers or provide recordings for pronunciation-sensitive text.

```json
{
  "schema": 1,
  "job_id": "neutral-pilot",
  "preset": "masked-pink-v1",
  "duration_s": 60,
  "transcript": "pilot.txt",
  "voice": {"provider": "flite", "voice": "slt", "rights_id": "flite-slt-internal"},
  "seed": 4009,
  "speech_trim_db": 0,
  "bed_trim_db": 0,
  "output": "Pilot"
}
```

The seed selects the left channel and seed + 1 selects the right. The engine measures each phrase over active 20 ms windows and calibrates to −24 dB relative to pooled stereo bed RMS. Each manual trim accepts −24 to +24 dB after calibration. The target ratio becomes −24 + speech trim − bed trim. A shared master gain aims for −23 LUFS-I with a −1 dBTP ceiling.

## Recorded speech

Use one mono or stereo PCM WAV per line at 8–192 kHz. Place files under the job directory and replace the voice object with the following structure, adding one entry per line in order.

```json
{"provider":"recording","takes":[{"line_id":1,"file":"take-001.wav","rights_id":"take-a"}]}
```

The local operator records approval in `rights.json` beside the job. Each entry binds the WAV bytes and the corresponding trimmed line encoded as UTF-8 without a line ending. Use lowercase SHA-256 hex digests. The operator must confirm the wording, permission and recording quality before marking internal use approved.

```json
{"take-a":{"internal_use":true,"sha256":"<WAV digest>","line_sha256":"<line digest>"}}
```

The renderer retains the original WAV bytes. To reuse a take, copy it into the next private job and reference the same approval record with matching text. Jobs and asset paths are local, relative and confined to their folders.
