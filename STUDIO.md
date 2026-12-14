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

## Speech

Import UTF-8 text or enter one phrase per nonblank line. Review the text and confirm internal rights before approval. The supplied offline Flite SLT voice supports plain English with limited punctuation. For recordings, choose one approved PCM WAV per line in the displayed order. WAVs are limited to 64 MB per take and 128 MB combined. The engine verifies the PCM format at render time. Original takes and exact text stay with the local job. Save a preset to reopen the approved revision.

Affirmations loop by default. Speech starts at the chosen second and repeats the whole script for as many complete passes as fit before the closing fade. No phrase is cut and no partial pass is added, so a short quiet tail can remain. **Loop affirmations → Off** plays each line once.

Voice and looping are on the Affirmations tab. The controls and readout below are under **Advanced Settings**, which starts collapsed. Schedule errors and a muted-speech warning stay visible either way.

* **Gap between lines** (default 0.5 s, up to 60) and **gap between passes** (default 2 s, up to 600) set the silence between phrases.
* **Playback order** follows the script. *Shuffled* reorders each pass and repeats identically for the same variation seed on the Nature tab.
* The panel counts affirmations, repetitions, occurrences and the time between repetitions for the full recording, using the approved takes. Changing these settings never alters or re-approves the script.
* A preview must be long enough for one complete pass.
* Presets saved with a script before looping existed still play once until you turn looping on.

Each unique take is generated once and reused. Every occurrence is calibrated against the background at its own position. The trim is relative to a measured −24 dB active-speech target. Check the disclosure, isolated speech and band flags in Verification.json. Speech may be audible. Whisper modes, collections, timed or per-line scheduling and live DSP are outside this build.

## Technical boundaries

The standard-library HTTP server binds IPv4 loopback. It checks Host, Origin and a custom header for writes. It serves named web assets, constrained JSON actions and range requests for known tracks in completed render folders. The browser never supplies an arbitrary filesystem path or executable. Keep it on a trusted machine. Other local applications can reach loopback. There are no user accounts, remote access controls or encryption of local files. Avoid tunnels or public forwarding.

`studio/recipes.py` translates form settings into schema 2 and calls the existing validator. `studio/__main__.py` runs the engine in one worker thread. Optional context-local callbacks supply stage checkpoints, leaving CLI jobs on the same synthesis and export paths. `studio/library.py` reads the local manifests and reduces an FFmpeg decode to waveform peaks. The browser draws the landscape and player and plays the returned audio. It does no synthesis.

`private/studio/recipes/` stores new versions and resolved jobs. `private/studio/scripts/` stores approved content. `renders/Preview-*/` and `renders/Studio-*/` store verified outputs and occupy disk until managed locally. These trees are ignored by Git. The seven chakra options and two hybrid variations retain the factory JSON under `presets/`. No commercial authorization or listening outcome is implied.

Run `python -B -m unittest discover -s tests -v` for the engine and server checks. See [the existing engine guide](ARCHITECTURE.md) for source rights, calibration and detailed limits.
