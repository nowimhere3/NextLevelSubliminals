"""Speech presentation, kept separate from voice generation.

Whisper-style is a processed treatment: it replaces pitch with shaped noise. It
is not a recording of a person whispering, and is always labelled as processed.
"""

import numpy as np

from .pitch import RATE

# Default speech-to-background level of each mode, before the operator's trim.
LEVEL_DB = {"masked": -24, "audible": 6, "whisper-style": 3, "whisper": 3}
MODES = tuple(LEVEL_DB)
LABEL = {"masked": "Masked speech",
         "audible": "Audible affirmations",
         "whisper-style": "Whisper-style (processed speech, not a genuine whisper)",
         "whisper": "True whisper (recorded whispered takes, as declared by the operator)"}
FRAME, HOP = 1024, 256


def whisperize(voice, seed):
    """Noise-excite the smoothed spectral envelope. Length and timing are unchanged."""
    signal = np.pad(voice.astype(float), (FRAME, FRAME))
    noise = np.random.default_rng(seed).standard_normal(len(signal))
    window = np.hanning(FRAME+1)[:-1]
    frequency = np.fft.rfftfreq(FRAME, 1/RATE)
    # Whisper has little energy below a few hundred hertz and a flatter upper spectrum.
    shape = frequency**2/(frequency**2+450**2) * np.clip(frequency/1000, .4, 6)**.35
    output, weight = np.zeros_like(signal), np.zeros_like(signal)
    for start in range(0, len(signal)-FRAME+1, HOP):
        spectrum = np.fft.rfft(signal[start:start+FRAME]*window)
        cepstrum = np.fft.irfft(np.log(np.abs(spectrum)+1e-7))
        cepstrum[60:-59] = 0   # drop pitch harmonics, keep formants
        envelope = np.exp(np.fft.rfft(cepstrum).real)
        hiss = np.fft.rfft(noise[start:start+FRAME]*window)
        hiss /= np.sqrt(np.mean(np.abs(hiss)**2))
        output[start:start+FRAME] += np.fft.irfft(envelope*hiss*shape)*window
        weight[start:start+FRAME] += window**2
    result = (output/np.maximum(weight, 1e-9))[FRAME:FRAME+len(voice)]
    level = np.sqrt(np.mean(voice.astype(float)**2)/max(np.mean(result**2), 1e-20))
    result *= min(level, .98/max(np.abs(result).max(), 1e-12))
    return result.astype("<f4")


def voiced_fraction(voice):
    """Share of active 40 ms frames with a clear pitch period. A rough indicator only."""
    low = voice[:len(voice)//6*6].astype(float).reshape(-1, 6).mean(axis=1)   # 8 kHz
    frames = low[:len(low)//320*320].reshape(-1, 320)
    if not len(frames):
        return 0.
    power = np.mean(frames**2, axis=1)
    frames = frames[power > power.max()*1e-3]
    voiced = 0
    for frame in frames:
        frame = frame-frame.mean()
        best = 0.
        for lag in range(20, 115):   # 400 Hz down to 70 Hz
            a, b = frame[:-lag], frame[lag:]
            best = max(best, a.dot(b)/np.sqrt(max(a.dot(a)*b.dot(b), 1e-20)))
        voiced += best > .55
    return voiced/max(1, len(frames))


def pan_gains(pan):
    """Constant power, scaled so that centre leaves both channels at unity."""
    if pan == 0:
        return 1., 1.
    angle = (pan+1)*np.pi/4
    return float(np.sqrt(2)*np.cos(angle)), float(np.sqrt(2)*np.sin(angle))
