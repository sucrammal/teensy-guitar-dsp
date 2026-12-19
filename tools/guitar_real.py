"""The tuner and the drive on the guitar clip (audio/baseline.wav).

    python tools/guitar_real.py

Tuner. The clip holds each open string four times. Every 2048 samples from
0.2 s to 2.2 s after each onset we run the Python ports of the sketch's three
estimators (tools/tuner_model.py) and score them, in cents, against a reference
taken from the same instant with four times the data: an 8192-sample Hann
window, zero-padded 8x, read at the string's fundamental (at its 2nd partial,
halved, for low E, whose fundamental is 16 dB below that partial).

Drive. Each string's first pluck goes through the firmware model
(tools/simulate_drive.py) at full drive. Aliased power is measured in the
0-15 kHz band, where the anti-alias filter is flat, against the same curve run
at 64x the sample rate.

Writes figs/guitar_tuner.png and prints the numbers quoted in the report.
"""
import pathlib, sys, numpy as np
from scipy import signal
from scipy.io import wavfile
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from tuner_model import (FS, NFFT, NACF, LAG_MIN, LAG_MAX, cents, parabolic_offset,
                         fft_estimates, acf, acf_estimate, ACF_SIGN_AS_WRITTEN,
                         ACF_SIGN_FIXED)
import simulate_drive as sd

ROOT = pathlib.Path(__file__).resolve().parent.parent
FIGS = ROOT / "figs"; FIGS.mkdir(exist_ok=True)
FSI = int(FS)
OPEN = [("E2", 82.41), ("A2", 110.00), ("D3", 146.83),
        ("G3", 196.00), ("B3", 246.94), ("E4", 329.63)]
NREF, PAD = 8192, 8


def onsets(x):
    """Pluck onsets: a 12 dB jump in 10 ms short-time energy, at least 1 s apart."""
    e = np.convolve(x ** 2, np.ones(441) / 441, "same")
    db = 10 * np.log10(e + 1e-12)
    idx, _ = signal.find_peaks(db[441:] - db[:-441], height=12, distance=FSI)
    return idx + 441


def partial(x, centre, f_guess):
    """Frequency and level (dB) of the spectral peak within +/-80 cents of f_guess."""
    seg = x[centre - NREF // 2: centre + NREF // 2] * np.hanning(NREF)
    X = np.abs(np.fft.rfft(seg, NREF * PAD))
    f = np.fft.rfftfreq(NREF * PAD, 1 / FS)
    m = np.where((f >= f_guess * 2 ** (-80 / 1200)) & (f <= f_guess * 2 ** (80 / 1200)))[0]
    k = m[np.argmax(X[m])]
    a, b, c = (20 * np.log10(X[k + i] + 1e-15) for i in (-1, 0, 1))
    return (k + parabolic_offset(a, b, c)) * FS / (NREF * PAD), b


def reference(x, centre, name, nominal):
    if name == "E2":                       # fundamental too weak: use the 2nd partial
        return partial(x, centre, 2 * nominal)[0] / 2
    return partial(x, centre, nominal)[0]


def which_partial(f, ref):
    """1, 2, 3 ... if f is within a semitone of that multiple of ref, else 0."""
    k = int(round(f / ref))
    return k if k >= 1 and abs(cents(f, k * ref)) < 100 else 0


def tuner_on_guitar(x, on):
    print("=== Tuner on the guitar clip ===")
    # What kind of clip is this? Onset spacing, repeat similarity, harmonicity.
    gaps = np.diff(on) / FS
    print(f"onset spacing: {gaps.min():.3f}-{gaps.max():.3f} s")
    dev = []
    for o in on[0:4]:
        for start in range(o + int(0.3 * FS), o + int(2.2 * FS), 4 * NACF):
            f2 = partial(x, start, 2 * 82.41)[0] / 2
            dev.append([abs(cents(partial(x, start, k * 82.41)[0] / k, f2)) for k in range(3, 8)])
    print(f"low E, partials 3-7 vs the 2nd: within {np.max(np.median(dev, 0)):.1f} cents of harmonic (median)")
    print("waveform correlation of plucks 2-4 with pluck 1 (1 s, best alignment):")
    for s, (name, _) in enumerate(OPEN):
        a = x[on[4 * s] + 2205: on[4 * s] + 2205 + FSI]
        reps = []
        for j in (1, 2, 3):
            b = x[on[4 * s + j] + 2205 - 300: on[4 * s + j] + 2205 + FSI + 300]
            c = signal.correlate(b, a, "valid")
            n = np.sqrt(np.convolve(b ** 2, np.ones(len(a)), "valid") * np.dot(a, a))
            reps.append(np.max(c / n))
        print(f"  {name}: " + " ".join(f"{r:.3f}" for r in reps))

    rows = []
    print(f"\n{'':4s} {'frames':>6s} {'h2-h1':>7s} | {'B on f0':>7s} {'B on 2f0':>8s} {'B err on f0':>11s} | "
          f"{'C as written':>12s} {'C fixed':>8s} | {'octave w/o rule':>15s}")
    allC, allCf = [], []
    for s, (name, nominal) in enumerate(OPEN):
        B, C, Cf, C0, lv = [], [], [], [], []
        for o in on[4 * s: 4 * s + 4]:
            for start in range(o + int(0.2 * FS), o + int(2.2 * FS), NACF):
                fr = x[start: start + NACF]
                centre = start + NACF // 2
                ref = reference(x, centre, name, nominal)
                _, fb = fft_estimates(fr)
                B.append((which_partial(fb, ref), cents(fb, ref)))
                C.append(cents(acf_estimate(fr, ACF_SIGN_AS_WRITTEN), ref))
                Cf.append(cents(acf_estimate(fr, ACF_SIGN_FIXED), ref))
                C0.append(abs(cents(acf_estimate(fr, ACF_SIGN_FIXED, octave_rule=False), ref)) > 600)
                lv.append(partial(x, centre, 2 * nominal)[1] - partial(x, centre, nominal)[1])
        B = np.array(B); C = np.array(C); Cf = np.array(Cf)
        on_f0 = B[:, 0] == 1
        r = dict(name=name, n=len(C), h21=np.median(lv), Bf0=np.mean(on_f0), Bh2=np.mean(B[:, 0] == 2),
                 Berr=np.median(B[on_f0, 1]) if on_f0.any() else np.nan,
                 C=np.median(C), Cf=np.median(Cf), oct=np.mean(C0))
        rows.append(r); allC.append(C); allCf.append(Cf)
        berr = f"{r['Berr']:+11.1f}" if on_f0.any() else f"{'-':>11s}"
        print(f"{name:4s} {r['n']:6d} {r['h21']:+7.1f} | {r['Bf0']:7.0%} {r['Bh2']:8.0%} {berr} | "
              f"{r['C']:+12.1f} {r['Cf']:+8.1f} | {r['oct']:15.0%}")
    allC = np.concatenate(allC); allCf = np.concatenate(allCf)
    print(f"\nall {len(allC)} frames, ACF: median |error| as written {np.median(np.abs(allC)):.1f} c, "
          f"fixed {np.median(np.abs(allCf)):.1f} c")
    print(f"  within 5 c of the reference: {np.mean(np.abs(allC) < 5):.0%} as written, "
          f"{np.mean(np.abs(allCf) < 5):.0%} fixed")
    print(f"  worst string median: {max(abs(r['C']) for r in rows):.1f} c as written, "
          f"{max(abs(r['Cf']) for r in rows):.1f} c fixed")
    print(f"  octave errors with the rule: {np.mean(np.abs(allCf) > 600):.1%}; "
          f"largest single-frame error, fixed: {np.abs(allCf).max():.1f} c")
    return rows


def tuner_figure(x, on):
    """Why the FFT methods fail on low E, and what the ACF sees instead."""
    plt.rcParams.update({"font.family": "serif", "font.size": 8, "axes.grid": True, "grid.alpha": 0.3})
    start = on[0] + int(0.5 * FS)
    fr = x[start: start + NACF]
    ref = reference(x, start + NACF // 2, "E2", 82.41)
    fig, axs = plt.subplots(1, 2, figsize=(3.4, 1.9))

    hann = 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(NFFT) / NFFT)
    Xc = np.abs(np.fft.rfft(fr[:NFFT] * hann))
    seg = x[start + NACF // 2 - NREF // 2: start + NACF // 2 + NREF // 2] * np.hanning(NREF)
    Xf = np.abs(np.fft.rfft(seg, NREF * PAD)); ff = np.fft.rfftfreq(NREF * PAD, 1 / FS)
    ax = axs[0]
    ax.plot(ff, 20 * np.log10(Xf / Xf.max() + 1e-9), lw=0.6, color="0.55", label="8192-pt")
    fc = np.arange(len(Xc)) * FS / NFFT
    ax.plot(fc, 20 * np.log10(Xc / Xc.max() + 1e-9), "o", ms=2.5, color="k", label="1024-pt bins")
    for k, col in [(1, "tab:green"), (2, "tab:red")]:
        ax.axvline(k * ref, ls=":", lw=0.7, color=col)
    ax.set(xlim=(0, 450), ylim=(-45, 3), xlabel="frequency (Hz)", ylabel="dB re peak",
           title="Low E, spectrum")
    ax.legend(fontsize=5.5, loc="lower right")

    r = acf(fr); lags = np.arange(len(r))
    ax = axs[1]
    ax.plot(lags[LAG_MIN:LAG_MAX + 1], r[LAG_MIN:LAG_MAX + 1] / r[0], lw=0.7, color="k")
    ax.axvline(FS / ref, ls=":", lw=0.7, color="tab:green")
    ax.axvline(FS / (2 * ref), ls=":", lw=0.7, color="tab:red")
    ax.set(xlabel="lag (samples)", title="Low E, ACF", ylabel="r / r[0]", ylim=(-1.05, 1.15))
    fig.tight_layout(); fig.savefig(FIGS / "guitar_tuner.png", dpi=300); plt.close(fig)
    print("wrote figs/guitar_tuner.png")


def band_asr(y, ref, d, fmax=15000.0):
    """Power of (y - reference) over power of the reference, both below fmax."""
    n = min(len(y), len(ref))
    y, r = y[:n], sd.delay(ref[:n], d)
    trim = 4096
    w = np.hanning(n - 2 * trim)
    Y = np.fft.rfft(y[trim:n - trim] * w); R = np.fft.rfft(r[trim:n - trim] * w)
    m = np.fft.rfftfreq(n - 2 * trim, 1 / FS) < fmax
    a = np.vdot(R[m], Y[m]).real / np.vdot(R[m], R[m]).real      # level match
    return 10 * np.log10(np.sum(np.abs(Y[m] - a * R[m]) ** 2) / np.sum(np.abs(a * R[m]) ** 2))


def drive_on_guitar(x, on, g=30.5):
    print(f"\n=== Drive on the guitar clip, g = {g}: error vs 64x reference below 15 kHz (dB) ===")
    print(f"{'':4s} {'naive':>7s} {'8x after':>13s} {'8x before':>9s}")
    res = []
    for s, (name, _) in enumerate(OPEN):
        o = on[4 * s]
        seg = x[o: o + 2 * FSI]
        seg = seg / np.max(np.abs(seg)) * 0.5
        ref = sd.reference(seg, g)
        v = (band_asr(sd.naive(seg, g), ref, 0.0),
             band_asr(sd.oversampled(seg, g), ref, sd.OS_DELAY),
             band_asr(sd.oversampled(seg, g, 0.4), ref, sd.OS_DELAY))
        res.append(v)
        print(f"{name:4s} {v[0]:7.1f} {v[1]:13.1f} {v[2]:9.1f}")
    res = np.array(res)
    print(f"range: naive {res[:,0].max():.1f} to {res[:,0].min():.1f}, "
          f"8x before clamp {res[:,2].max():.1f} to {res[:,2].min():.1f}")
    # sanity check of the metric itself on the worst-case sine
    t = np.arange(2 * FSI) / FS
    sine = 0.13 * np.sin(2 * np.pi * 5000 * t)
    ref = sd.reference(sine, g)
    print(f"same metric, 5 kHz sine: naive {band_asr(sd.naive(sine, g), ref, 0.0):.1f}, "
          f"8x before clamp {band_asr(sd.oversampled(sine, g, 0.4), ref, sd.OS_DELAY):.1f}")


if __name__ == "__main__":
    fs, x = wavfile.read(ROOT / "audio" / "baseline.wav")
    assert fs == FSI
    x = x[:, 0].astype(np.float64) / 32768.0
    on = onsets(x)
    on = on[(on / FS > 4.0)][:24]           # skip the quiet lead-in; 6 strings x 4 plucks
    assert len(on) == 24
    tuner_on_guitar(x, on)
    tuner_figure(x, on)
    drive_on_guitar(x, on)
