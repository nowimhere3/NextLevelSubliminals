<!-- sideline-provenance: {"gameId":"game_local_33317117bd1619b1","clientRef":"ref_1797264116146_42b9ec46","playerInstanceId":"antigravity-75d0ee43","playerType":"antigravity","provider":"antigravity","model":"gemini-4-hydrogen","effort":"medium","at":"2026-12-14T16:01:56.157Z"} -->
<!-- sideline-scout-outcome: {"outcome":"COMPLETE"} -->
<!-- sideline-work: {"work":["SCOUT"],"tags":["AUDIO-DSP","SUBLIMINALS","BINAURAL-BEATS","OPEN-SOURCE"]} -->

# Subliminal Production Methods — Scout Report

**Play:** Subliminal Production Methods  
**Game:** NextLevelSubliminals (`game_local_33317117bd1619b1`)  
**Limits Observed:** Read-only · no installations · no code changes (mandatory Sideline report only)

---

## 1. Masked Speech Subliminals

### How It Works
- **Documented Engineering:** A spoken voice track (affirmations/suggestions) is attenuated in gain (typically -18 dB to -40 dB below the masker, or mixed near the auditory masking threshold) and layered beneath a louder masking signal such as pink/brown noise, rain/ocean ambience, or music. Psychoacoustic simultaneous masking (frequency-domain overlap) and temporal masking reduce conscious intelligibility of the speech.
- **Spoken Voice Source Required?** **Yes.** Requires recorded speech or synthesized speech (TTS).

### Open-Source / Free Libraries & Tools
- **Mixing & Gain Control:** `FFmpeg` (`amix`, `volume`, `loudnorm` filters), `SoX`, `pydub` (Python high-level audio slicing/gain), `soundfile` + `numpy` (direct PCM array mixing).
- **TTS (if generating voice):** `Piper` (local neural TTS), `Coqui TTS`, `eSpeak NG`.
- **Masker Generation:** `scipy.signal` / `numpy` (white/pink/brown noise synthesis), `Audacity` (GUI/Nyquist).

### Engineering vs. Unverified Claims
- **Documented:** Energetic and psychoacoustic masking reliably renders speech unintelligible or undetectable to conscious listening while keeping it mathematically present in the mixed waveform (unless lossy compression discards low-level components).
- **Unverified:** Claims that masked, unintelligible speech bypasses conscious skepticism to reliably induce behavioral change, habit formation, or cognitive reprogramming lack consistent, replicated clinical evidence.

---

## 2. Silent Frequency-Shifted Subliminals

### How It Works
- **Documented Engineering:** Inspired by US Patent 5,159,703 (Lowery, 1992). Speech is band-limited (e.g., high-pass ~80–300 Hz, low-pass ~3–4 kHz) and modulated onto a high-frequency carrier wave (typically 14.5–19 kHz) via Amplitude Modulation (AM) or Single-Sideband (SSB) suppressed-carrier modulation.
- **Technical Constraints:** Digital audio is bounded by the Nyquist frequency (`sample_rate / 2`, e.g., 22,050 Hz for 44.1 kHz audio). Exceeding Nyquist causes aliasing back into audible frequencies. Lossy codecs (MP3/AAC) often aggressively low-pass filter >16–18 kHz, destroying the modulated signal; lossless PCM (`WAV`/`FLAC`) at ≥44.1–96 kHz is required. Consumer speakers/headphones and adult hearing also roll off sharply above 15–17 kHz.
- **Spoken Voice Source Required?** **Yes.** Requires a spoken or TTS voice signal to modulate onto the carrier.

### Open-Source / Free Libraries & Tools
- **DSP & Modulation:** `scipy.signal` (Hilbert transform for SSB via `hilbert()`, Butterworth/FIR bandpass filters, FFT inspection) + `numpy` + `soundfile`.
- **GUI / Scripting:** `Audacity` with `Nyquist` (Lisp-based DSP scripts for carrier multiplication and Nyquist-safe cutoff).
- **CLI / Synthesis:** `CSound`, `SuperCollider`, `FFmpeg` (for lossless encoding/resampling).

### Engineering vs. Unverified Claims
- **Documented:** AM/SSB frequency shifting cleanly moves speech energy into near-ultrasonic bands in lossless digital files, and standard DSP tools can verify its spectrum.
- **Unverified:** Claims that the human ear, cochlea, or nervous system can "demodulate" ultrasonic/near-ultrasonic AM/SSB carriers back into intelligible subconscious speech are unsupported by auditory physiology and peer-reviewed evidence.

---

## 3. Binaural Beats (Accompanying Audio Layer)

### How It Works
- **Documented Engineering:** Two pure sine tones of slightly different frequencies are presented independently to each ear via stereo headphones (e.g., 200 Hz left, 210 Hz right). The physical airwaves do not mix; instead, the **Superior Olivary Complex (SOC)** in the brainstem detects the continuous Interaural Phase Difference (IPD) and generates a perceived rhythmic amplitude beat equal to the frequency difference (e.g., 10 Hz).
- **Production Requirements:** Requires stereo separation (headphones/earbuds); mono playback collapses the effect into a physical *monaural beat*. Carrier tones are typically 100–500 Hz for optimal phase-locking, with beat offsets in standard bands (e.g., 1–40 Hz).
- **Spoken Voice Source Required?** **No.** Synthesized purely from stereo sine oscillators, though frequently layered beneath masked speech or ambient music.

### Open-Source / Free Libraries & Tools
- **Synthesis:** `numpy` + `soundfile` (trivial stereo `sin(2*pi*f*t)` generation), `scipy.signal`, `SoX` (`synth` sine), `FFmpeg` (`aevalsrc` / `sine` filters).
- **Real-time / Interactive:** `Web Audio API` (`OscillatorNode` + `StereoPannerNode`), `SuperCollider`, `Tone.js`, `Audacity`.

### Engineering vs. Unverified Claims
- **Documented:** Brainstem generation of the binaural beat illusion in the SOC and weak subcortical Frequency-Following Responses (FFR) are well-established neurophysiology.
- **Unverified:** Claims of reliable, targeted "brainwave entrainment" (e.g., forcing deep sleep, focus, anxiety relief, or subconscious receptivity) show mixed, small-effect, or null results in controlled studies when compared against placebo, ambient noise, or monaural beats.

---

## Comparison Summary

| Technique | Voice Source? | Key Mechanism | Primary Open-Source Stack | Evidence Status |
| :--- | :--- | :--- | :--- | :--- |
| **Masked Speech** | Yes | Gain attenuation + psychoacoustic masking | `FFmpeg`, `SoX`, `pydub`, `Piper` | Masking physics documented; behavioral efficacy unverified |
| **Silent Frequency-Shifted** | Yes | AM/SSB modulation onto 14.5–19 kHz carrier | `scipy.signal`, `numpy`, `soundfile`, `Audacity Nyquist` | Signal modulation documented; biological demodulation unverified |
| **Binaural Beats** | No | Stereo sine offset processed in brainstem SOC | `numpy`, `SoX`, `FFmpeg`, `Web Audio API` | SOC illusion documented; strong cortical entrainment/clinical claims unverified |
