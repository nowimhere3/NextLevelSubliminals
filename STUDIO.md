# NextLevel Studio · operator guide

Run `python -B -m studio` at the Game root or open **NextLevel Studio.cmd**. The default address is [http://127.0.0.1:8848/](http://127.0.0.1:8848/). If Sideline Preview accepts a URL, use this same address after starting the command in Terminal. The full interface was tested in local Chromium. Use a local desktop browser if your embedded preview restricts loopback, downloads or media playback. Only the server process that owns the port needs to stay open.

## First session

Try **Heart Chakra → Nature**. Reduce Okanagan snowmelt by 3 dB and check Wind in the trees. Set wind to −8 dB and lower the Nature sounds mixer by 2 dB. Select **Preview 15s**, then press Play. Switch between Master mix and Nature under the recording title. The saved example **River Glass · Wind & Water** includes these edits and selects one minute of FLAC. The factory River Glass remains intact.

* **Music** offers the original arrangement or one replacement instrument family for all strikes and one for sustained voices. Choose a singing bowl, bell, chime, glass bowl or felt keys. Pick a pad, drone or sine texture. Harmonics scales the additive partials. Room depth changes the relative wet signal. Exact tonic overrides the selected note at that octave. Clear the field to resume A4-based tuning. The engine rejects out-of-range voicings.
* **Nature** uses approved recordings of snowmelt, stream and wind. Checking a new source adds it to the scene. Unchecking removes it. The two snowmelt perspectives in the factory arrangements move together. Synthesized drops and optional white, pink and brown noise are labeled separately. A seed changes event and score variation.
* **Frequencies** adds one optional layer. Absolute carriers are independent of the musical reference. In binaural mode left and right receive the center frequency minus and plus half the difference. Use stereo headphones to compare the channels. Monaural mode combines them. Isochronic mode uses the pulse rate. Set a hold and ramp to change the carrier and difference together. Solfeggio is a fixed selection. Short previews stop at the actual point in a transition. A layer starting later will be absent. When shortening a recipe, keep explicit end and ramp times within the new duration.
* **Mixer** settings are render controls. Playback volume acts immediately. Levels are relative dB trims before common mastering. Resonance and instruments share the music bus. Fields, synthesized drops and noise share the environmental bus. A trim within a bus changes its internal balance. The engine normalizes the finished program, so solo playback can be substantially louder than that sound in a full mix. Lower the volume before auditioning. Use the dry reference for speech alone.
* **Output** permits one active render. Time and progress reflect the current stage. Metering and external codec runs may have no percentage. Cancellation is cooperative and an active FFmpeg step may have to finish. Keep the server open until cancellation or verification completes. Jobs retain the settings at submission. The waveform and playback controls always belong to the loaded file. The waveform shows actual decoded peaks normalized separately for each track.
* **Library** scans completed engine folders with a job, provenance manifest, verification and master. A verified label describes the recorded QA result at creation. Use Recipe for settings and speech disclosure. Select a recording with the play button. Long files may start playing before their complete waveform has been calculated. Raw research folders and unrelated audio files are excluded.

## Overnight recordings

Choose **Output → Duration** or enter a whole number of seconds up to 28,800. Moving from a shorter duration to one hour or longer initially selects FLAC with optional stems off. Change either setting afterward if needed. The size of a FLAC is an estimate. Allow the full temporary space shown and keep the computer awake.

At 30 minutes and above, progress combines all stages. Time remaining uses recent throughput and can change substantially at a stage boundary. **Pause** stops at a cooperative check. Wait for **Unfinished recordings** to show the job. **Resume** uses its saved settings, even after reopening Studio. A partially written stage or audio file may run again. **Discard** permanently removes that job's unfinished work. Short recordings and previews still use **Cancel**. See [recovery details](OVERNIGHT.md).

Use **Nature → Advanced settings** for the seed, coloured noise and variation of short field recordings. Choose Kokoro Heart or Piper Cori for natural speech. Keep **Loop** on for repeated complete passes. Inspect timing and review the disclosure before listening.

Launching Studio again on its usual port reuses the running version. If a restart is required, finish or pause any job and close that server before opening the new version. Refresh the browser after restarting.

## Speech

The everyday workflow is four choices: **an approved script, a voice, a speech mode and Loop On / Off**. Everything else is under **Advanced Settings**.

Write, import (UTF-8) or open a collection, then **Review & approve**. The approval binds the exact text. Changing the text removes it. Changing between synthetic voices keeps it. Lines are never cut, shortened or rewritten; a line a voice cannot read as written is refused with its line number.

### Voices

Neural voices are optional and run offline on the CPU. Install them once:

```powershell
python -B tts/setup.py
```

| Voice | Engine | Line limit |
| --- | --- | ---: |
| Heart, Bella, Nicole (soft), Michael, Emma | Kokoro-82M | 300 characters |
| Norman, Cori | Piper | 300 characters |
| Flite SLT · legacy fallback | FFmpeg with Flite | 2,000 characters |
| Your own recordings | one PCM WAV per line | 2,000 characters |

Voices that are not installed are listed as such and cannot be chosen. Spell out numbers. Flite accepts only basic punctuation; neural voices also accept colons, semicolons, curly quotes and dashes. Listen before relying on a pronunciation. The **play button** beside the voice speaks a fixed neutral sentence, not your script. For recordings it plays your first approved take.

Each neural take is made once and kept in `private/tts/cache`. Kokoro does not synthesize identically twice, so keep that folder if a later render must match an earlier one. Piper output is repeatable.

### Speech modes

| Mode | What you hear | Level against the background |
| --- | --- | ---: |
| Masked | Affirmations under the music, each occurrence calibrated to the sound at that moment | −24 dB |
| Audible affirmations | Clear foreground speech, also suited to guided-meditation recordings | +6 dB |
| Whisper-style | A **processed** breathy treatment of the chosen voice. It is not a genuine whisper | +3 dB |
| True whisper | Your own recordings, which you declare as whispered when approving them | +3 dB |
| Background only | No speech | none |

The **Affirmations** fader trims the main voice from these levels. Masked calibration follows the local background. The other modes hold one level per take against the whole programme, so the voice does not pump with the music. No mode promises that words are or are not heard. There is no ultrasonic or other silent-speech processing.

### Collections

**Save collection** stores the workspace under a name, as a draft or as an approved version. Open it from **Saved collections…**. Approving an unchanged draft updates its collection. Saving again under an existing name points that name at the new text; earlier approved revisions stay on disk. Each collection is approved on its own.

Under **Advanced Settings → Combine approved collections**, tick others to have the main voice read them after the workspace script, in the order ticked, as one list (up to 16 scripts and 2,000 lines).

### Repetition and timing

Affirmations loop by default: the whole list repeats for as many complete passes as fit before the closing fade, so a short quiet tail can remain. **Off** plays each line once. **Gap between lines** (default 0.5 s), **gap between passes** (default 2 s), start time and order are in Advanced Settings. *Shuffled* reorders each pass and repeats identically for the same variation seed on the Nature tab. A preview must be long enough for one complete pass.

The readout counts lines, passes and occurrences for the full recording using the real takes. If more than 40 neural takes are still to be made, it says so and fills in after the first preview or render. A long script takes a while the first time: on the test machine (i5-12400F, CPU only) Kokoro needed about 0.4 seconds per second of speech, or two and a half minutes for 200 short lines. Later timing changes reuse the measurement.

### Additional voices

**Add a voice** (up to four voices) gives each its own collection, voice, mode, level, start, gaps, order, loop, stereo position, **M**ute and **S**olo. Where voices overlap they are turned down so the combined speech measures no louder against the background than the loudest of them alone. A voice 20 dB or more below that one is left as set. A masked voice under an audible one is covered by both the music and the other voice.

Speech renders retain unprocessed dry references, exact transcripts and a disclosure naming every voice and mode. Whisper-style also retains treated audio. Long renders with stems enabled include the speech mix and, for layered speech, separate voice tracks in the output format. For long recordings, see the summary in `Verification.json` and each occurrence in `Schedule.jsonl.gz`. Short recordings keep occurrences in the verification file. Read the disclosure before playing speech to anyone.

Presets saved before voices existed keep Flite (or their recordings) and masked mode. Presets saved before looping existed still play once.

## Technical boundaries

The standard-library HTTP server binds IPv4 loopback. It checks Host, Origin and a custom header for writes. It serves named web assets, constrained JSON actions and range requests for known tracks in completed render folders. The browser never supplies an arbitrary filesystem path or executable. Keep it on a trusted machine. Other local applications can reach loopback. There are no user accounts, remote access controls or encryption of local files. Avoid tunnels or public forwarding.

`studio/recipes.py` translates form settings into schema 2 and calls the existing validator. `studio/__main__.py` runs the engine in one worker thread. Optional context-local callbacks supply stage checkpoints, leaving CLI jobs on the same synthesis and export paths. `studio/library.py` reads the local manifests and reduces an FFmpeg decode to waveform peaks. The browser draws the landscape and player and plays the returned audio. It does no synthesis.

`private/studio/recipes/` stores new versions and resolved jobs. `private/studio/scripts/` stores approved content and `private/studio/collections/` the named collections. `renders/Preview-*/` and `renders/Studio-*/` store verified outputs and occupy disk until managed locally. These trees are ignored by Git. The seven chakra options and two hybrid variations retain the factory JSON under `presets/`. No commercial authorization or listening outcome is implied.

Run `python -B -m unittest discover -s tests -v` for the engine and server checks. See [the existing engine guide](ARCHITECTURE.md) for source rights, calibration and detailed limits.
