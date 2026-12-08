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
    # steady middle third, so onsets and release are not in the window
    seg = x[len(x) // 3: len(x) // 3 + n] * np.hanning(n)
    return np.fft.rfftfreq(n, 1 / FS), np.abs(np.fft.rfft(seg)) / (n / 4)


def welch(x):
    return signal.welch(x, fs=FS, nperseg=8192, window="hann")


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
        a, b = np.argmin(np.abs(f - 2 * cut)), np.argmin(np.abs(f - 4 * cut))
        print(f"   set {cut:5d} Hz -> -3dB at {f[i3[0]] if len(i3) else float('nan'):7.0f} Hz, "
              f"{H[cut][b]-H[cut][a]:6.1f} dB/octave above cutoff (ideal -12.0)")


if __name__ == "__main__":
    bitcrush()
    drive()
    lowpass()
