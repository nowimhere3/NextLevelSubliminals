<!-- sideline-provenance: {"gameId":"game_local_33317117bd1619b1","clientRef":"ref_autodesign_d668e4a8391ca045f3ba","playerInstanceId":"codex-d9db2fe6","playerType":"codex","provider":"codex","model":"gpt-6.2-astra","effort":"high","at":"2026-12-14T16:02:44.164Z"} -->
<!-- sideline-work: {"work":["DESIGN"],"tags":["AUDIO-DSP","OFFLINE-TTS","STEREO","HEARING-SAFETY"]} -->

# Mini Subliminal Rendering Engine

Render one affirmation per input line as quiet spoken audio under pink noise. The proposed first release produces one 60-second, 48 kHz, 24-bit stereo PCM WAV. A local command-line renderer is sufficient. The deliverable from this Play is the design.

## Signal path

```text
Written lines → local Piper voice → resample and schedule → speech gain ─┐
Fixed seed → 60 seconds of pink noise → masker gain ─────────────────────┼→ stereo sum
Optional later → left/right oscillators → tone gain ─────────────────────┘      ↓
                                                              fades and master gain
                                                                               ↓
                                                               PCM WAV → readback checks
```

1. **Voice and timing.** Use Piper with a locally stored voice model and configuration. Synthesize each nonblank line once, in order, and resample from the voice’s native rate with SciPy’s polyphase resampler. Leave half a second between lines. After the last line, let the masker continue. Reject empty input, silent synthesis or a script that exceeds the available time, and report its measured duration. Reserve 50 ms at each end for fades so every accepted line plays in full. Choose the voice for the intended language and use after reviewing its model card. [Piper](https://github.com/OHF-Voice/piper1-gpl) · [Voice licensing guidance](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/LICENSING.md)
2. **Independent layers.** Use NumPy for float mixing and seeded noise generation. Give each layer its own gain and mute, and have each supply exactly 2,880,000 stereo frames. Center the mono voice equally in both channels. Generate a separate pink-noise stream for each channel and match their RMS levels. Start the voice 24 dB below the masker, comparing RMS over the same speech-active intervals before summing. Keep the stems available in memory for solo checks.
3. **Master and export.** Apply short end fades, then one gain adjustment shared by both channels. Aim for −23 LUFS integrated with a −1 dBTP ceiling. If the ceiling requires a quieter mix, accept it and report the achieved loudness. Write a candidate WAV with SoundFile. Have FFmpeg measure integrated loudness and true peak with its EBU R128 filter, and release the file only after readback passes. [FFmpeg meter](https://ffmpeg.org/ffmpeg-filters.html#ebur128-1)

## Where the Scout findings shaped the design

| Scout finding | Design decision and limitation |
|---|---|
| Masked speech requires a voice and a spectrally overlapping masker. | Keep voice and noise separately measurable. The Scout’s −18 to −40 dB range gives a starting point. A fixed gain difference cannot establish inaudibility across phrases, listeners or playback devices. |
| Binaural beats use different tones delivered to each ear and require no voice. | Reserve a separate, default-off stereo layer. A later test could check 200 Hz on the left and 210 Hz on the right in the solo tone stem. Headphone channel separation matters for that listening mode. |
| Shifted speech occupies a carrier band that codecs and playback hardware can attenuate. | Defer this mode. Sample-rate selection depends on the highest occupied sideband plus filter margin. For example, a 19 kHz carrier with a 4 kHz upper sideband reaches 23 kHz, beyond the 22.05 kHz Nyquist limit at 44.1 kHz. A retained spectral band alone establishes neither silence nor speech perception. |

The Scout also flags uncertainty about behavioral effects. Acceptance criteria cover signal delivery, routing and playback quality. [Verified Scout report](../AntiGravity/2026-12-14_10-02_Subliminal_Production_Methods.md)

## Verification and hearing safety

Reopen the WAV and verify PCM format, bit depth, sample rate, two active channels, exact frame count and the true-peak ceiling. Check finite samples before encoding. With the seed and master gain held fixed, subtract the masker-only mix from the full float mix and verify that the residual matches the scheduled, gain-adjusted voice through the same fades. This catches a missing speech layer even when the WAV sounds plausible.

For listening QA, audition the solo voice for wording and the final mix for clicks or unexpectedly prominent speech. Start playback low. Use the solo control to inspect quiet words instead of raising headphone volume. LUFS and dBTP describe the file. Sound pressure at the ear also depends on the device, headphones and volume setting, and exposure accumulates with listening time. [WHO safe-listening guidance](https://www.who.int/news-room/questions-and-answers/item/deafness-and-hearing-loss-safe-listening)

## First Build milestone and Head Coach decisions

Approve a masked-speech-only offline prototype with one voice and one seeded masker. Its acceptance run should render two known lines with networking disabled, pass the readback and residual checks, and reject an overlong script with its measured duration. No audio was rendered in this Design Play.

Head Coach approval is needed to start Build, select the voice and its intended distribution use, and accept the initial masking and mastering levels for listening review. Binaural tones and frequency shifting are outside the proposed first milestone.
