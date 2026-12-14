# NextLevelSubliminals

Build 1 renders an internal 60-second listening copy on Windows. It places each approved line once under independently seeded stereo pink noise. Lines begin after a 50 ms opening fade, with a half-second gap between lines. The bed continues to the closing fade.

## Run locally

Use the project root in PowerShell. The tested stack is Python 3.14.2, NumPy 2.5.4 and Gyan FFmpeg/FFprobe 9.0.2 full on PATH. The renderer checks the binary hashes in `nls/media.py`. Revalidate the fixtures before updating either pin.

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
