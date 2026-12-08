"""Measure each effect from the captures in recordings/ and compare to theory.

    python tools/analyze.py

Prints the numbers behind the report's figures. Nothing here is fitted: every
"theory" column is a closed-form prediction made before the measurement.
"""
import pathlib, numpy as np
from scipy.io import wavfile
from scipy import signal

R = pathlib.Path(__file__).resolve().parent.parent / "recordings"
FS = 44100


def load(name):
    fs, x = wavfile.read(R / name)
    x = (x[:, 0] if x.ndim > 1 else x).astype(np.float64) / 32768.0
    assert fs == FS, f"{name} is {fs} Hz, not {FS}"
    return x


def spectrum(x, n=1 << 16):
    """FFT of the steady part of a capture.

    Recordings are started and stopped by hand, so the tone sits at an
    arbitrary offset. Locating the sustained stretch beats taking a fixed
    slice, which can straddle silence and quietly bias every level.
    """
    e = np.convolve(x ** 2, np.ones(2048) / 2048, mode="same")
    hi = np.where(e > 0.5 * e.max())[0]
    c = (hi[0] + hi[-1]) // 2
    s = max(0, min(c - n // 2, len(x) - n))
    seg = x[s:s + n] * np.hanning(n)
    return np.fft.rfftfreq(n, 1 / FS), np.abs(np.fft.rfft(seg)) / (n / 4)


def welch(x, smooth=True):
    f, P = signal.welch(x, fs=FS, nperseg=8192, window="hann")
    return (f, smooth_octave(f, P)) if smooth else (f, P)


def smooth_octave(f, P, frac=6.0):
    """Average P over a 1/frac-octave window.

    A chirp is not stationary, so each Welch window catches the sweep at a
    different phase and the raw PSD ripples by a few dB. The pattern depends
    on where the recording started, so it does not cancel in a ratio of two
    captures. Smoothing removes it, and 1/6 octave is still far finer than
    anything a 2nd-order response does.
    """
    out = np.empty_like(P)
    r = 2 ** (1 / (2 * frac))
    for i, fi in enumerate(f):
        if fi <= 0:
            out[i] = P[i]
            continue
        m = (f >= fi / r) & (f <= fi * r)
        out[i] = P[m].mean() if m.any() else P[i]
    return out


def fold(f):
    """Where a component at f actually lands after sampling at FS."""
    f %= FS
    return FS - f if f > FS / 2 else f


def bitcrush():
    print("=== Bitcrusher: SQNR vs word length ===")
    print(f"{'bits':>5s} {'measured':>10s} {'6.02N+1.76':>12s} {'per-bit step':>14s}")
    prev = None
    for b in [16, 12, 8, 6, 4, 2]:
        f, X = spectrum(load(f"sine1k_bits{b}.wav"))
        k = np.argmin(np.abs(f - 1000))
        sig = np.sum(X[k - 3:k + 4] ** 2)
        snr = 10 * np.log10(sig / (np.sum(X ** 2) - sig))
        step = "" if prev is None else f"{(prev[1]-snr)/(prev[0]-b):13.2f}"
        print(f"{b:5d} {snr:9.1f}dB {6.02*b+1.76:11.1f}dB {step}")
        prev = (b, snr)


def drive():
    print("\n=== Drive: harmonic generation and aliasing (5 kHz input) ===")
    for name in ["sine5k_drive_0.5.wav", "sine5k_drive_30.wav"]:
        f, X = spectrum(load(name))
        db = 20 * np.log10(X + 1e-12)
        pk, _ = signal.find_peaks(db, height=db.max() - 70, distance=40)
        print(f"\n{name}")
        print(f"  {'found':>10s} {'dBc':>8s}   origin")
        for i in sorted(pk[np.argsort(db[pk])[::-1]][:9], key=lambda j: f[j]):
            # which odd harmonic of 5 kHz folds to here?
            origin = next((f"{h}f = {h*5000} Hz" + ("" if h * 5000 < FS / 2 else " (folded)")
                           for h in range(1, 32, 2)
                           if abs(fold(h * 5000) - f[i]) < 30), "?")
            print(f"  {f[i]:9.1f}Hz {db[i]-db.max():7.1f}   {origin}")


def lowpass():
    print("\n=== Lowpass: magnitude response vs 2nd-order theory ===")
    f, Pc = welch(load("chirp_clean.wav"))
    probe = [50, 100, 200, 400, 800, 1600, 3200, 6400, 12800]
    files = [(200, "chirp_lp_200.wav"), (1000, "chirp_lp_1000.wav"), (5000, "chirp_lp_5000.wav")]
    H = {}
    for cut, name in files:
        _, Pf = welch(load(name))
        h = 10 * np.log10(Pf / Pc)
        H[cut] = h - np.median(h[(f > 40) & (f < 120)])   # normalise in the passband
    print(f"{'Hz':>7s}" + "".join(f"{c:>10d}Hz" for c, _ in files))
    for p in probe:
        i = np.argmin(np.abs(f - p))
        print(f"{f[i]:7.0f}" + "".join(f"{H[c][i]:12.1f}" for c, _ in files))
    print("\n  -3 dB point and roll-off:")
    for cut, _ in files:
        i3 = np.where((f > cut / 5) & (H[cut] < -3))[0]
        # the chirp only reaches 20 kHz at the very last instant, so the top
        # octave is too sparsely excited to measure a slope in
        hi = min(4 * cut, 15000)
        lo = hi / 2
        a, b = np.argmin(np.abs(f - lo)), np.argmin(np.abs(f - hi))
        note = "" if hi == 4 * cut else f"  [measured {lo:.0f}-{hi:.0f} Hz: sweep ends at 20k]"
        print(f"   set {cut:5d} Hz -> -3dB at {f[i3[0]] if len(i3) else float('nan'):7.0f} Hz, "
              f"{H[cut][b]-H[cut][a]:6.1f} dB/octave (ideal -12.0){note}")


def dfs_harmonics(f0=5000.0, amp_in=0.13, drive=30.5):
    """Predict harmonic AMPLITUDES from the DFS of the distorted waveform.

    The output of a memoryless nonlinearity driven by a sine is periodic with
    the input period, so it has a Discrete Fourier Series. Evaluating the
    sketch's own lookup table at 64x oversampling gives the true harmonic
    coefficients before any aliasing, and folding them to baseband predicts
    what the 44.1 kHz capture must contain -- location and level, not just
    location. Defaults match the sine5k_drive_30 capture.
    """
    print("\n=== Drive: DFS-predicted harmonic levels vs measured ===")
    table = np.tanh(2.5 * np.linspace(-1, 1, 257))     # the sketch's curve
    OS, H = 64, 1024
    n = np.arange(OS * H)
    y = np.interp(np.clip(drive * amp_in * np.sin(2 * np.pi * n / H), -1, 1),
                  np.linspace(-1, 1, 257), table)
    a = np.abs(np.fft.rfft(y)) / (len(n) / 2)
    a /= a[H]                                           # relative to fundamental

    x = load("sine5k_drive_30.wav")
    f, X = spectrum(x)
    X = X / X[np.argmin(np.abs(f - f0))]
    print(f"  {'harm':>5s} {'true':>10s} {'lands at':>10s} {'DFS':>9s} {'measured':>10s} {'diff':>7s}")
    for h in range(3, 20, 2):
        pred = 20 * np.log10(a[h * H] + 1e-12)
        land = fold(h * f0)
        i = np.argmin(np.abs(f - land))
        meas = 20 * np.log10(X[max(0, i - 4):i + 5].max())
        print(f"  {h:4d}f {h*f0:9.0f}Hz {land:9.0f}Hz {pred:8.1f}dB {meas:9.1f}dB {meas-pred:+6.1f}")


if __name__ == "__main__":
    bitcrush()
    drive()
    dfs_harmonics()
    lowpass()
