# Build 2 · Offline scene renderer

## One job, one clock

```text
JSON → job.load_job → validated Scene → disk check → private staging
                            │
      scores → voices → stereo room ── music bus ─┐
      ledger → regions + events ───── nature bus ─┼─ sum, fade → frozen background
      frequency curves → phase ─── frequency bus ─┘                    │
      approved text → Flite or takes → schedule → calibrate against ──┘
                                                     │
                 mixed program + separate buses → common gain
                     → encode → full decode → QA + hashes → rename
```

`job.py` shares input checks, voice approval and output boundaries. `render.py` owns scratch allocation, cleanup and promotion. Schema 1 still runs the original fixed pilot. Schema 2 runs `scene.py` and `production.py`. Both use the same pinned local media tools. No server, plugin host or secondary synthesis runtime is required.

Copy a [recipe](presets/heart.json) to `private/` to experiment. Required fields are `schema: 2`, `name`, `output` (unused folder name), `duration_s` (integer 2–43,200), `seed` (unsigned 32-bit integer), `format` (`wav` or `flac`) and `scores`. Provide at least one score, nature layer or frequency layer. Each list accepts up to 16 entries. Use empty lists to omit buses. `stems: true` adds full-length, master-gain WAVs for active background buses. Times are seconds. The renderer resolves durations and score boundaries to 48,000 frames per second.

## Musical controls

`pitch.py` maps Root, Sacral, Solar Plexus, Heart, Throat, Third Eye and Crown to C, D, E, F, G, A and B by default. These associations are configurable musical conventions. Example tuning object with an alternate note, a fixed octave-four Heart tonic and pure ratios relative to each tonic follows.

```json
{"a4_hz":440,"mapping":{"Root":"C#"},"root_hz":{"Heart":340},"temperament":"just"}
```

* The default is A4 = 432 Hz and `equal`. A4 accepts 300–600 Hz. Spell pitch classes using uppercase letters and sharps. The equal-tempered tonic is A4 × 2^((MIDI − 69)/12). An octave-four override takes priority and scales by powers of two.
* An interval of 0 plays the tonic, 7 a fifth, 12 an octave and 19 a fifth above the octave. In `just`, the twelve ratios are 1, 16/15, 9/8, 6/5, 5/4, 4/3, 45/32, 3/2, 8/5, 5/3, 9/5 and 15/8. Negative intervals use the octave below. Fundamentals must be 30–8,000 Hz. Additive and modal partials are limited to below 16 kHz.
* A score contains a `chakra`, `octave`, `pads` and `strikes`. Up to 128 rows share a 60-second performance pattern. Held rows are `[instrument, semitones, entry, amplitude, pan, release, warmth]`. A negative entry establishes a tone before the opening fade. Strikes use the first five columns. Amplitude is linear, pan runs from −0.85 to +0.85, and warmth scales the additive partials.
* `music.py` offers a moving `sine`, additive `drone`, detuned `pad` and decaying `felt`, `bronze`, `glass`, `bell` and `chime` modes. Bronze uses inharmonic modes and split resonances. Each score accepts `gain_db` and an `instruments` object keyed by kind. Override `gain_db`, `attack_s`, `decay_scale`, `pan`, additive `warmth` or pad `detune_cents` as applicable. Set the latter to 0 to omit the second oscillator.
* Overlap scores for simultaneous chakras or a journey. Interior boundaries use sine-squared fades. Endpoints at the outside of the scene use shared master fades. Later phrases vary spacing, entrances, register, dynamics, omissions and position with seeded draws. Long renders synthesize through the phrase boundaries. Extending a job preserves its musical design, although whole-program levels and the closing fade change.

This complete two-chakra example works without field recordings. Save it as `private/journey.json` and run `python -m nls render private/journey.json --output Journey01`.

```json
{
  "schema":2, "name":"Root Chakra - C to Heart Chakra - F", "output":"Journey",
  "duration_s":90, "seed":34, "format":"flac", "stems":true,
  "tuning":{"a4_hz":432,"temperament":"just"},
  "scores":[
    {"chakra":"Root","octave":2,"end_s":50,"fade_s":10,
     "pads":[["drone",0,-3,0.5,0,59,0.9],["pad",7,-1,0.25,-0.2,55,1]],
     "strikes":[["bronze",24,8,0.2,0.3],["felt",19,30,0.24,-0.15]]},
    {"chakra":"Heart","octave":2,"start_s":40,"fade_s":10,
     "instruments":{"pad":{"detune_cents":1.6},"glass":{"gain_db":-2}},
     "pads":[["pad",0,-4,0.6,0,61,0.8],["pad",12,0,0.3,-0.2,53,1]],
     "strikes":[["glass",19,9,0.2,0.3],["felt",24,22,0.25,-0.1]]}
  ],
  "room":{"seconds":5.4,"wet":0.35,"width":1.2,"seed":19}
}
```

The stereo room uses a seeded, darkening impulse response, discrete early reflections and streaming overlap-add. Tail length is 0.3–12 seconds. `wet` sets relative wet RMS from 0 to 1, `width` scales side energy from 0 to 2. A separate room seed keeps reflections fixed when the performance seed changes. Blue Hour and Porcelain Sky use this to match the broad spectral balance of the approved studies.

## Independent frequency layers

```json
[
  {"type":"binaural","carrier_hz":[[0,180],[10,180],[35,174]],
   "difference_hz":[[0,6],[9,6],[31,4]],"start_s":8,"end_s":52,"gain_db":-30,"fade_s":9},
  {"type":"sine","solfeggio_hz":528,"gain_db":-36}
]
```

Use this array as `frequencies` when desired. A fixed number or a list of increasing [local second, Hz] pairs defines a carrier or difference. Begin at zero. Equal adjacent values hold, intervening values ramp linearly, and the last value holds. Preserve all explicit endpoints when shortening a recipe. The oscillator integrates each segment, carrying the accumulated cycles across knots and block edges.

* `sine` sends one frequency to both ears. A Solfeggio selection replaces the absolute carrier with 174, 285, 396, 417, 528, 639, 741, 852 or 963 Hz. Neither setting follows the A4 tuning.
* `binaural` routes center minus half the difference left and center plus half right. `monaural` sends the average to both channels. `isochronic` uses the difference as a raised-cosine pulse rate. Differences accept 0.05–40 Hz, and physical carriers remain within 30–8,000 Hz.
* The frequency bus starts at −24 dBFS nominal peak plus each layer's `gain_db` (default −30, range −96 to −12), before common mastering. A frequency-only master will be normalized like any other program. Use quiet playback for isolated tones. The seven chakra recipes use no independent pair.

## Nature asset policy and processing

`nature.py` resolves `asset` names in the private [asset ledger](private/nature/assets.json). Each field recording needs a local WAV, FLAC or MP3, `internal_use: true` and a matching SHA-256 digest. Retain the credit, category, source and rights URLs, checked date and scope with each entry. The local ledger and each job's provenance preserve the full records. All three assets are restricted in this project to internal listening. Commercial approval remains false. No reference master is an engine input.

| Asset | Recording and source | Recorded basis |
| --- | --- | --- |
| snow | [Okanagan Mountain snowmelt, Extemporalist](https://commons.wikimedia.org/wiki/File:Snowmelt_flowing_into_lake_at_Okanagan_Mountain_Provincial_Park.flac) | CC0 1.0 |
| wind | [Lower Geyser Basin wind in trees, Peter Comley / NPS](https://www.nps.gov/yell/learn/photosmultimedia/sounds-soundscapes.htm) | [Yellowstone sound library statement](https://www.nps.gov/yell/learn/photosmultimedia/soundlibrary.htm) |
| stream | [Geyser Hill stream, Peter Comley / NPS](https://www.nps.gov/yell/learn/photosmultimedia/sounds-soundscapes.htm) | Same Yellowstone public domain statement |

For new rain, forest, ocean, fire, bird or waterfall sources use a new ledger key and the same approval procedure. A category alone grants no rights. Use `offset_s`, optional `length_s`, `hp` and `lp` in Hz per region. A single FFmpeg pass retains filter and sample-rate conversion state. Short sources use an overlap of `overlap_s` (default 4, capped at one third of the region). The crossfade moves from constant power toward constant sum as correlation rises. Below −0.6 correlation, select new boundaries. Different source lengths and `swell_s` cycles with optional `phase` in turns reduce synchronized repeats.

Omit `pan` to retain field stereo or pan a mono projection from −1 to +1. Set relative `gain_db` after region RMS matching. A single panned layer or a group at one pan position uses linked channel gain to preserve its position. A full master requires signal in both channels. Distributed scenes balance the two channel energies after widening, so pan sets relative placement within the scene. An explicit instrument pan override also opts out of music channel matching.

`droplets` uses seeded, moving short events with gain and optional pan. The optional `white`, `pink` and `brown` layers use independent continuous FFmpeg noise streams. None of the supplied recipes enables them.

## Mixing, speech and release checks

`blocks.py` spools stereo float32 in 262,144-frame blocks. Voices use elapsed integer frames, the room keeps unplayed tails, and event windows include preceding tails. Working audio memory depends on concurrent voices, overlaps and room length. Disk use scales with time. A 30-minute float bus needs 691.2 MB, and a 24-bit WAV needs about 518.4 MB. Budget extra space for regions, stems and full decode checks. WAV switches to RF64 automatically for large programs. The longest duration verified in this build is 30 minutes.

Music and nature are balanced and metered independently. Music starts at −24 LUFS-I. `nature_lu` offsets the field bus from that nominal level when music is present. Individual gains change relative contributions inside a bus. Use `music_gain_db` and `nature_gain_db` after bus matching to change their balance. Common fades last up to 3.2 and 5.1 seconds. A single master gain targets −24 LUFS-I with 0.2 dB margin beneath the −3 dBTP ceiling. Peak protection takes priority. An explicit `master_gain_db` locks comparison gain while retaining output checks.

Omit `content` for backgrounds. The local [compatibility job](private/compatibility.json) adds the approved pilot. Supply a project-relative `folder` inside `private/`, a folder-relative `transcript`, its exact byte digest as `approved_sha256`, and a [Build 1 voice object](README.md#recorded-speech). Optional `start_s` defaults to 5 and `trim_db` to 0. Original recordings, UTF-8 bytes, dry reference, scheduled stem and disclosure remain local. Only the internal SLT voice or hash-approved recordings are accepted.

`speech.py` schedules whole phrases with no speech in the outer fades. Optional `content` fields are `loop` (default false), `line_gap_s` (0.5), `pass_gap_s` (2) and `order` (`sequential` or `shuffled`, seeded by the recipe seed). Without them a recipe renders one pass as before. Looping adds complete passes only, up to 20,000 occurrences. `Speech.wav` carries the full schedule, `Dry speech.wav` holds each line once, and `Verification.json` records every occurrence under `speech.schedule` with totals under `speech.repetition`. Each occurrence is calibrated against the already mixed bed over active 20 ms windows within 40 dB of its strongest window. Target is −24 dB plus trim with ±0.25 dB tolerance. FFmpeg sums the two streams independently and the muted-control subtraction must recover the voice within 10⁻⁶. Quiet flags mark either ear more than 12 dB below its phrase-average bed power. In 250–500, 500–2,000 and 2,000–6,000 Hz, the 95th percentile of the higher speech-to-bed ratio across ears triggers review above target +12 dB. Inspect flagged frames and audition even when no flags appear. These measurements cannot establish perceptual masking.

`Job.json` captures the effective recipe. `Verification.json` records calibration, join positions, loudness, true peak, mono loss and decoded PCM hashes. `Provenance.json` binds tools, source modules, assets and files. A wrong format or frame count, clipping, non-finite audio, excessive decode error, true peak above −3 dBTP or master mono loss exceeding 9 dB fails promotion. Technical success leaves listening review pending.

The current speech path allows 2,000 nonblank lines within 64,000 transcript bytes and one take per line, capped at 64 MB each and 128 MB total. Unique takes are generated once, spooled to the render folder and read one at a time. Approved input bytes stay in memory. Each script stays within those limits; one voice may combine up to 16 scripts and 2,000 lines (see Build 4 below). Resumable overnight renders are not yet verified. Listening approval and commercial clearance are separate decisions.

## Build 4 · Voices, presentation and layers

Voice generation and presentation are separate. `nls/voices.py` turns text into verified, cached WAV takes (`tts/worker.py` in its own environment, no network). Those takes enter the same `Media.phrase` path as recordings. `nls/present.py` holds mode levels, the whisper-style treatment and panning. `nls/speech.py` schedules and measures.

A schema 2 `content` object also accepts `mode` (`masked`, `audible`, `whisper-style`, `whisper`), `trim_db` (−24 to +12), `pan` (−1 to 1), `name`, and `more` (further approved scripts read by the same voice). `voice` may be `{"provider": "neural", "voice": "piper-cori"}`. `whisper` requires a recording voice marked `"whispered": true`. Top-level `layers` lists up to three additional voices in the same shape. Omitting the new fields gives the previous behaviour.

**Whisper-style** replaces each short-time spectrum with seeded noise shaped by its cepstral envelope, keeping length and timing. It removes pitch; it does not model a real whisper, and `voiced_fraction` in the report is only a rough indicator.

**Overlap rule.** Every occurrence is first calibrated alone. In time order, wherever the summed voices measure more than 0.1 dB above the loudest contributor's own ratio against the same background, contributors within 20 dB of it are lowered by the excess. Gains only fall. `Verification.json` records `pooled_db`, `overlap_trim_db`, `combined_db` and per-band measurements of the combined speech against the actual background. These are physical measurements, not evidence of perceptual masking.

