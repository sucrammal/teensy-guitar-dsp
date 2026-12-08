"""Write the synthetic test signals used to measure each effect.

    python tools/make_test_signals.py

Stereo 16-bit 44.1 kHz, matching the Teensy's fixed rate so macOS never
resamples. Both channels identical: the sketch processes the left channel and
fans out, but a stereo file keeps playback level the same on either side.
"""
import numpy as np, pathlib
from scipy.io import wavfile

FS = 44100
AMP = 0.8          # -1.9 dBFS: near full scale for SQNR, with headroom
OUT = pathlib.Path(__file__).resolve().parent.parent / "audio"


def t(seconds):
    return np.arange(int(FS * seconds)) / FS


def write(name, mono, fade_ms=10):
    assert np.max(np.abs(mono)) <= 1.0, f"{name} clips"
    # A sweep ends mid-cycle, so without this the file clicks on stop and
    # smears broadband energy across every spectrum measured from it.
    n = int(FS * fade_ms / 1000)
    ramp = 0.5 * (1 - np.cos(np.pi * np.arange(n) / n))
    mono = mono.copy()
    mono[:n] *= ramp
    mono[-n:] *= ramp[::-1]
    stereo = np.column_stack([mono, mono])
    wavfile.write(OUT / name, FS, (stereo * 32767).astype(np.int16))
    print(f"{name:24s} {len(mono)/FS:4.1f}s  peak {np.max(np.abs(mono)):.2f}")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)

    # Harmonic distortion + quantisation: one clean tone, everything else is
    # the effect's own doing.
    write("sine_1k.wav", AMP * np.sin(2 * np.pi * 1000 * t(5)))

    # Aliasing: tanh is odd, so harmonics land at 15k, 25k, 35k, 45k. Only
    # 15k fits below Nyquist; the rest fold back to 19.1k, 9.1k and 900 Hz,
    # none of which are multiples of 5k. The 900 Hz one is plainly audible.
    write("sine_5k.wav", AMP * np.sin(2 * np.pi * 5000 * t(5)))

    # Filter magnitude response: the output envelope traces |H(f)| directly.
    x = t(10)
    f0, f1 = 20.0, 20000.0
    phase = 2 * np.pi * f0 * (f1 / f0) ** (x / x[-1]) * x[-1] / np.log(f1 / f0)
    write("chirp_20_20k.wav", AMP * np.sin(phase - phase[0]))

    # Same response via Welch: PSD(out) / PSD(in). Noisier but no sweep-rate
    # artefacts, and it doubles as the quantisation-noise-floor source.
    rng = np.random.default_rng(0)       # seeded: the repo must reproduce
    write("noise_white.wav", AMP * rng.uniform(-1, 1, FS * 10))

    # Intermodulation: a nonlinearity makes sum/difference products at 1 kHz
    # and 11 kHz that neither tone contains.
    write("twotone_5k_6k.wav",
          AMP / 2 * (np.sin(2 * np.pi * 5000 * t(5)) + np.sin(2 * np.pi * 6000 * t(5))))
