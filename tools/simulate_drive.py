"""Bit-faithful offline model of drive_os.ino: naive vs 8x oversampled tanh.

    python tools/simulate_drive.py

Runs the firmware's exact arithmetic (257-point tanh lookup with linear
interpolation, the 192-tap Kaiser FIR from aa_filter.h, polyphase x8
interpolation and decimation, int16 output) on the repo's test signals and the
guitar baseline. Each path is scored against a reference made by running the
same curve at 64x and band-limiting to 20 kHz with a near-ideal filter, so the
reference contains every legitimate harmonic below Nyquist and no aliases.

    alias-to-signal ratio (ASR) = power(out - ref) / power(ref), in dB

Writes figures to figs/ and prints the numbers quoted in the report.
"""
import pathlib, numpy as np
from scipy import signal
from scipy.io import wavfile
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = pathlib.Path(__file__).resolve().parent.parent
FIGS = ROOT / "figs"; FIGS.mkdir(exist_ok=True)
FS, L = 44100, 8

# --- firmware pieces -------------------------------------------------------
TABLE = np.tanh(2.5 * np.linspace(-1, 1, 257)).astype(np.float32)


def shape(x):
    xi = np.clip(x, -1.0, 1.0)
    pos = (xi + 1.0) * 128.0
    i = np.minimum(pos.astype(np.int64), 255)
    frac = pos - i
    out = TABLE[i] + frac * (TABLE[i + 1] - TABLE[i])
    return np.where(pos >= 256, TABLE[256], out)


def load_aa():
    txt = (ROOT / "drive_os" / "aa_filter.h").read_text()
    body = txt[txt.index("{") + 1:txt.index("}")]
    return np.array([float(v) for v in body.replace("\n", "").split(",") if v.strip()])


H = load_aa()


def to_int16(v):
    return np.clip(v * 32767.0, -32768, 32767).astype(np.int16) / 32768.0


def naive(x, g):
    return to_int16(shape(g * x))


def oversampled(x, g, headroom=1.0):
    """headroom=1.0 is drive_os.ino as committed. headroom=0.4 moves the
    sketch's makeup gain inside the object, ahead of the int16 clamp."""
    up = np.zeros(len(x) * L); up[::L] = x
    up = signal.lfilter(H, 1.0, up) * L          # == the polyphase loop
    y = signal.lfilter(H, 1.0, shape(g * up))[::L]
    return to_int16(headroom * y)


OS_DELAY = (len(H) - 1) / L                      # two linear-phase FIRs at 8x: 23.875 samples


def reference(x, g, R=64):
    """Same curve at 64x, then a long near-ideal 20 kHz lowpass. No aliasing."""
    up = signal.resample_poly(x, R, 1, window=("kaiser", 12.0))
    y = shape(g * up)
    return signal.resample_poly(y, 1, R, window=("kaiser", 12.0))


def delay(x, d):
    """Fractional delay by d samples (FFT phase ramp)."""
    n = len(x); k = np.fft.rfftfreq(n)
    return np.fft.irfft(np.fft.rfft(x) * np.exp(-2j * np.pi * k * d), n)


def align(y, ref, d=0.0):
    """Delay the reference by the path's known group delay (fractional for the
    oversampled path), then fit a gain, so only distortion of the wrong kind
    remains in y - ref."""
    n = min(len(y), len(ref))
    y, ref = y[:n], delay(ref[:n], d)
    trim = 4096
    y, ref = y[trim:n - trim], ref[trim:n - trim]
    a = np.dot(y, ref) / np.dot(ref, ref)
    return y, a * ref


def asr_db(y, ref, d=0.0):
    y, r = align(y, ref, d)
    return 10 * np.log10(np.sum((y - r) ** 2) / np.sum(r ** 2))


def read(name, seconds=None, start=0.0):
    fs, x = wavfile.read(ROOT / "audio" / name)
    x = (x[:, 0] if x.ndim > 1 else x).astype(np.float64) / 32768.0
    s = int(start * fs)
    return x[s:s + int(seconds * fs)] if seconds else x[s:]


def spec(x, n=1 << 15):
    c = len(x) // 2
    seg = x[c - n // 2:c + n // 2] * np.hanning(n)
    X = np.abs(np.fft.rfft(seg)) / (n / 4)
    return np.fft.rfftfreq(n, 1 / FS), 20 * np.log10(X + 1e-12)


def sine_alias_db(y, f0=5000.0):
    """Aliased power / harmonic power for a sine input, exactly.

    5 kHz has a period of exactly 441 samples at 44.1 kHz, so a rectangular
    window of 74 periods puts every harmonic AND every alias on an exact bin:
    no leakage, no reference signal needed. Bins at true harmonics below
    Nyquist (5k, 15k) are signal; every other bin is alias (or int16 noise).
    """
    P, n = 441, 441 * 74
    c = len(y) // 2
    Y = np.abs(np.fft.rfft(y[c - n // 2:c - n // 2 + n])) ** 2
    Y[0] = 0
    k0 = int(round(f0 * n / FS))
    legit = [h * k0 for h in range(1, 100) if h * f0 < FS / 2]
    sig = Y[legit].sum()
    return 10 * np.log10((Y.sum() - sig) / sig)


def fold(f):
    f %= FS
    return FS - f if f > FS / 2 else f


if __name__ == "__main__":
    plt.rcParams.update({"font.family": "serif", "font.size": 8,
                         "axes.grid": True, "grid.alpha": 0.3})

    # ---------- Fig: AA filter -------------------------------------------
    w, Hw = signal.freqz(H, worN=1 << 15, fs=FS * L)
    fig, ax = plt.subplots(figsize=(3.4, 2.0))
    ax.plot(w / 1e3, 20 * np.log10(np.abs(Hw) + 1e-12), lw=0.8, color="k")
    for f0 in [15, 25, 35, 45]:
        ax.axvline(f0, ls=":", lw=0.6, color="tab:red" if f0 > 20 else "tab:green")
    ax.set(xlim=(0, 60), ylim=(-130, 5), xlabel="frequency (kHz)",
           ylabel="|H| (dB)", title="192-tap Kaiser anti-alias FIR at 352.8 kHz")
    fig.tight_layout(); fig.savefig(FIGS / "aa_filter.png", dpi=300); plt.close(fig)

    # ---------- 5 kHz sine, conditions of the sine5k_drive_30 capture ------
    f0, amp, g = 5000.0, 0.13, 30.5
    x = amp * np.sin(2 * np.pi * f0 * np.arange(FS * 2) / FS)
    yn, yo, yf = naive(x, g), oversampled(x, g), oversampled(x, g, 0.4)
    fig, axs = plt.subplots(3, 1, figsize=(3.4, 4.2), sharex=True)
    for ax, y, t in [(axs[0], yn, "(a) naive: tanh at 44.1 kHz"),
                     (axs[1], yo, "(b) 8x oversampled, as committed"),
                     (axs[2], yf, "(c) 8x oversampled, gain before clamp")]:
        f, D = spec(y); D -= D.max()
        ax.plot(f / 1e3, D, lw=0.6, color="k")
        ax.set(ylim=(-140, 5), ylabel="dBc", title=t)
    pk = []
    for h in range(3, 16, 2):
        land = fold(h * f0)
        f, D = spec(yn); D -= D.max()
        i = np.argmin(np.abs(f - land)); lvl = D[max(0, i - 3):i + 4].max()
        pk.append((h, h * f0, land, lvl))
        if h * f0 > FS / 2 and lvl > -80:
            axs[0].annotate(f"{h}f", (land / 1e3, lvl), fontsize=6, color="tab:red",
                            ha="center", xytext=(0, 3), textcoords="offset points")
    axs[0].annotate("3f", (15, pk[0][3]), fontsize=6, color="tab:green",
                    ha="center", xytext=(0, 3), textcoords="offset points")
    axs[2].set_xlabel("frequency (kHz)")
    fig.tight_layout(); fig.savefig(FIGS / "drive_sine5k.png", dpi=300); plt.close(fig)

    print("=== 5 kHz sine, amp 0.13, drive 30.5 ===")
    fo, Do = spec(yo); Do -= Do.max()
    ff, Df = spec(yf); Df -= Df.max()
    print(f"{'harm':>5s} {'true Hz':>8s} {'lands':>7s} {'naive':>8s} {'os':>8s} {'os fix':>8s}  (dBc)")
    for h, ft, land, lvl in pk:
        i = np.argmin(np.abs(fo - land))
        lo, lf = Do[max(0, i - 3):i + 4].max(), Df[max(0, i - 3):i + 4].max()
        print(f"{h:4d}f {ft:8.0f} {land:7.0f} {lvl:8.1f} {lo:8.1f} {lf:8.1f}")
    for gd in [1, 4, 8, 16, 30.5]:
        up = np.zeros(len(x) * L); up[::L] = x
        up = signal.lfilter(H, 1.0, up) * L
        pkv = np.abs(signal.lfilter(H, 1.0, shape(gd * up))[::L]).max()
        print(f"  drive {gd:5.1f}: decimator output peak {pkv:.3f} x full scale")

    # ---------- ASR vs drive: sine and real guitar ------------------------
    gtr = read("baseline.wav", seconds=8.0, start=0.5)
    gtr = gtr / np.max(np.abs(gtr)) * 0.5
    drives = [1, 2, 4, 8, 16, 30.5]
    res = {"sine 5 kHz": [], "guitar": []}
    print("\n=== alias-to-signal ratio (dB) vs drive ===")
    print(f"{'drive':>6s} {'5k naive':>9s} {'5k os':>7s} {'5k fix':>7s} "
          f"{'gtr naive':>10s} {'gtr os':>7s} {'gtr fix':>8s}")
    for gd in drives:
        row = []
        for key, sig in [("sine 5 kHz", x), ("guitar", gtr)]:
            r = reference(sig, gd) if key == "guitar" else None
            outs = (naive(sig, gd), oversampled(sig, gd), oversampled(sig, gd, 0.4))
            if key.startswith("sine"):
                v = tuple(sine_alias_db(o) for o in outs)
            else:
                v = tuple(asr_db(o, r, d) for o, d in zip(outs, (0, OS_DELAY, OS_DELAY)))
            res[key].append(v); row += list(v)
        print(f"{gd:6.1f} " + " ".join(f"{v:8.1f}" for v in row))

    fig, ax = plt.subplots(figsize=(3.4, 2.2))
    for key, c in [("sine 5 kHz", "k")]:
        a = np.array(res[key])
        ax.semilogx(drives, a[:, 0], "-o", ms=3, lw=0.8, color=c, label="naive (44.1 kHz)")
        ax.semilogx(drives, a[:, 1], ":^", ms=3, lw=0.8, color=c, label="8x, as committed")
        ax.semilogx(drives, a[:, 2], "--s", ms=3, lw=0.8, color=c, label="8x, gain before clamp")
    ax.set(xlabel="drive gain", ylabel="aliased / wanted power (dB)",
           title="Aliased power vs drive, 5 kHz sine")
    ax.set_xticks(drives); ax.set_xticklabels([str(d) for d in drives])
    ax.legend(fontsize=6, loc="center right")
    fig.tight_layout(); fig.savefig(FIGS / "asr_vs_drive.png", dpi=300); plt.close(fig)

    # ---------- cost ------------------------------------------------------
    macs_os = L * (len(H) // L) + len(H)
    print(f"\nMACs per output sample: naive 0, oversampled {macs_os} "
          f"(+{L} table lookups vs 1)")
    print(f"= {macs_os * FS / 1e6:.1f} M MAC/s at 44.1 kHz")
