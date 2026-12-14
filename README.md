# NextLevelSubliminals

An offline Windows renderer for native 48 kHz soundscapes and optional approved speech. Build 2 uses editable scores, modal instruments, a stereo room and locally cleared field recordings. The original Build 1 pilot is still available below. All output is for internal review.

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
