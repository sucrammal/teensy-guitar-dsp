"""Real-guitar results from audio/baseline.wav (electric guitar, recorded by us).

    python tools/guitar_real.py

1. Tuner: segments the clip into plucks, runs Python ports of the firmware's
   three estimators (A FFT peak, B parabolic, C ACF with the octave rule) on a
   frame 150 ms after each onset, and reports each against the nearest
   equal-tempered note. There is no ground-truth label, so we report the
   estimate, its nearest note and the B-vs-C disagreement.
2. Drive: runs one sustained note through the firmware model (simulate_drive)
   naive and fixed at full drive, plots spectrograms, and measures the share of
   output power that falls OFF the note's harmonic series (aliases are
   inharmonic; legitimate distortion is harmonic).
"""
import pathlib, sys, numpy as np
from scipy import signal
from scipy.io import wavfile
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from simulate_drive import naive, oversampled, FS

ROOT = pathlib.Path(__file__).resolve().parent.parent
FIGS = ROOT / "figs"; FIGS.mkdir(exist_ok=True)
plt.rcParams.update({"font.family": "serif", "font.size": 8})
NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def note_of(f):
    m = 69 + 12 * np.log2(f / 440.0)
    k = int(round(m))
    return f"{NOTES[k % 12]}{k // 12 - 1}", 440 * 2 ** ((k - 69) / 12), 100 * (m - k)


def parab(a, b, c):
    den = a - 2 * b + c
    if abs(den) < 1e-12: return 0.0
    d = 0.5 * (a - c) / den
    return d if -1 <= d <= 1 else 0.0


def est_fft(frame, N=1024):
    X = np.abs(np.fft.rfft(frame[:N] * np.hanning(N))) / (N / 2)
    k = 2 + int(np.argmax(X[2:N // 2 - 1]))
    a, b, c = (20 * np.log10(X[k + i] + 1e-12) for i in (-1, 0, 1))
    return k * FS / N, (k + parab(a, b, c)) * FS / N


def est_acf(frame, N=2048, lo=98, hi=630, tol=0.85, octave_rule=True):
    x = frame[:N]
    r = np.array([np.dot(x[:N - l], x[l:]) / (N - l) for l in range(hi + 2)])
    best = lo + int(np.argmax(r[lo:hi + 1]))
    if octave_rule:
        for l in range(lo + 1, best):
            if r[l] > tol * r[best] and r[l] >= r[l - 1] and r[l] >= r[l + 1]:
                best = l; break
    return FS / (best - parab(r[best - 1], r[best], r[best + 1]))


def onsets(x):
    e = np.convolve(x ** 2, np.ones(441) / 441, "same")
    db = 10 * np.log10(e + 1e-12)
    rise = db[441:] - db[:-441]
    idx, _ = signal.find_peaks(rise, height=12, distance=int(1.0 * FS))
    return idx + 441


if __name__ == "__main__":
    fs, x = wavfile.read(ROOT / "audio" / "baseline.wav")
    x = x[:, 0].astype(np.float64) / 32768.0
    on = onsets(x)

    print(f"=== Tuner on real guitar: {len(on)} plucks in {len(x)/FS:.0f} s ===")
    rows = []
    for i, o in enumerate(on):
        fr = x[o + int(0.15 * FS): o + int(0.15 * FS) + 2048]
        fa, fb = est_fft(fr)
        fc = est_acf(fr)
        fc0 = est_acf(fr, octave_rule=False)
        name, ft, cc = note_of(fc)
        rows.append((o / FS, name, ft, fa, fb, fc, fc0))
        print(f"{o/FS:6.2f}s {name:4s} A {fa:7.2f}  B {fb:7.2f}  C {fc:7.2f} ({cc:+5.1f}c)"
              f"  B-C {1200*np.log2(fb/fc):+6.1f}c  C-no-rule {fc0:7.2f}")
    R = np.array([[r[2], r[3], r[4], r[5], r[6]] for r in rows])
    cA = 1200 * np.log2(R[:, 1] / R[:, 0]); cB = 1200 * np.log2(R[:, 2] / R[:, 0])
    cC = 1200 * np.log2(R[:, 3] / R[:, 0]); cBC = 1200 * np.log2(R[:, 2] / R[:, 3])
    oct0 = np.mean(np.abs(np.abs(1200 * np.log2(R[:, 4] / R[:, 3])) - 1200) < 50)
    print(f"\n|A - nearest note| median {np.median(np.abs(cA)):.0f}c, max {np.abs(cA).max():.0f}c")
    print(f"|B - nearest note| median {np.median(np.abs(cB)):.1f}c, max {np.abs(cB).max():.1f}c")
    print(f"|C - nearest note| median {np.median(np.abs(cC)):.1f}c, max {np.abs(cC).max():.1f}c")
    print(f"|B - C| median {np.median(np.abs(cBC)):.1f}c, max {np.abs(cBC).max():.1f}c")
    print(f"octave errors without the rule: {oct0:.0%} of plucks")
    notes = sorted(set(r[1] for r in rows), key=lambda n: [r[2] for r in rows if r[1] == n][0])
    print("notes found:", ", ".join(f"{n} x{sum(r[1]==n for r in rows)}" for n in notes))

    # pitch track through one pluck: real strings start sharp and settle
    o = on[len(on) // 2]
    track = []
    for t0 in np.arange(0.05, 2.5, 0.05):
        s = o + int(t0 * FS)
        fr = x[s:s + 2048]
        if np.sqrt(np.mean(fr ** 2)) < 1e-3: break
        track.append((t0, est_acf(fr)))
    track = np.array(track)
    ref = np.median(track[len(track) // 2:, 1])
    print(f"pitch track pluck @{o/FS:.1f}s: first frame {1200*np.log2(track[0,1]/ref):+.1f}c vs settled")

    # ---------- drive on real guitar -------------------------------------
    o = on[len(on) // 2]
    seg = x[o: o + int(2.0 * FS)]
    seg = seg / np.max(np.abs(seg)) * 0.5
    g = 30.5
    yn, yf = naive(seg, g), oversampled(seg, g, 0.4)
    f0 = est_acf(seg[int(0.15 * FS):int(0.15 * FS) + 2048])

    def inharmonic_db(y):
        # steady part, high resolution, Hann; power within +/-1.5% of k*f0 is harmonic
        s = y[int(0.3 * FS): int(0.3 * FS) + (1 << 15)] * np.hanning(1 << 15)
        P = np.abs(np.fft.rfft(s)) ** 2
        f = np.fft.rfftfreq(1 << 15, 1 / FS)
        k = np.round(f / f0)
        harm = (k >= 1) & (np.abs(f - k * f0) <= 0.015 * k * f0 + 3)
        band = f > 40
        return 10 * np.log10(P[band & ~harm].sum() / P[band & harm].sum())

    xin = seg
    print(f"\n=== Drive on real guitar (note f0 {f0:.1f} Hz, g = {g}) ===")
    print(f"off-harmonic / harmonic power: input {inharmonic_db(xin):.1f} dB, "
          f"naive {inharmonic_db(yn):.1f} dB, 8x fixed {inharmonic_db(yf):.1f} dB")

    fig, axs = plt.subplots(1, 2, figsize=(3.4, 2.1), sharey=True)
    for ax, y, t in [(axs[0], yn, "naive (44.1 kHz)"), (axs[1], yf, "8x, gain before clamp")]:
        f, tt, S = signal.spectrogram(y, FS, window="hann", nperseg=2048, noverlap=1536)
        S = 10 * np.log10(S / S.max() + 1e-14)
        ax.pcolormesh(tt, f / 1e3, S, vmin=-90, vmax=0, cmap="magma", shading="auto",
                      rasterized=True)
        ax.set(title=t, xlabel="time (s)")
    axs[0].set_ylabel("frequency (kHz)")
    fig.tight_layout(); fig.savefig(FIGS / "guitar_drive.png", dpi=300); plt.close(fig)
    print("wrote figs/guitar_drive.png")


def per_string_table(x, on):
    """Per open string: ACF vs equal temperament, pluck-to-pluck spread, and
    whether the FFT methods found the fundamental or the 2nd harmonic."""
    out = {}
    for o in on:
        fr = x[o + int(0.15 * FS): o + int(0.15 * FS) + 2048]
        fa, fb = est_fft(fr); fc = est_acf(fr); fc0 = est_acf(fr, octave_rule=False)
        name, ft, _ = note_of(fc)
        if not 70 < fc < 360: continue          # not an open string (clip's lead-in/out)
        out.setdefault(name, []).append((ft, fa, fb, fc, fc0))
    print("\n=== Per open string (real guitar) ===")
    print(f"{'note':>4s} {'n':>2s} {'ACF vs ET':>10s} {'spread':>7s} {'B lands on':>11s} {'A lands on':>11s}")
    for name, v in sorted(out.items(), key=lambda kv: kv[1][0][0]):
        v = np.array(v); ft = v[0, 0]
        c = 1200 * np.log2(v[:, 3] / ft)
        def which(col):
            r = v[:, col] / v[:, 3]
            h = np.round(r).astype(int)
            return ",".join(sorted({f"h{k}" if abs(1200*np.log2(rr/k)) < 100 else "?" for rr, k in zip(r, h)}))
        print(f"{name:>4s} {len(v):2d} {np.median(c):+9.1f}c {np.ptp(c):6.1f}c {which(2):>11s} {which(1):>11s}")
    return out


if __name__ == "__main__":
    per_string_table(x, on)
