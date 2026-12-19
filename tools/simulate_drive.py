"""Offline model of drive_os.ino: the same tanh curve naive, and 8x oversampled.

    python tools/simulate_drive.py

Follows the sketch's arithmetic step for step: the 257-point tanh table with
linear interpolation, the 192-tap Kaiser FIR read from aa_filter.h, polyphase
x8 interpolation, the curve at 352.8 kHz, decimation, and the int16 output
stage. tools/host_test compiles the sketch itself on a PC and checks this
model against it sample by sample.

Aliasing is measured exactly for sine inputs. A 5 kHz sine repeats every 441
samples, so an FFT over 74 whole periods (no window) puts every harmonic and
every alias on its own bin. Bins at 5 and 15 kHz are wanted output; every
other bin is error. Other test frequencies are chosen on the same bin grid.

Writes figs/aa_filter.png, figs/drive_sine5k.png, figs/drive_sweep.png and
prints the numbers quoted in the report.
"""
import pathlib, numpy as np
from scipy import signal
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = pathlib.Path(__file__).resolve().parent.parent
FIGS = ROOT / "figs"; FIGS.mkdir(exist_ok=True)
FS, L = 44100, 8
MAKEUP = 0.4                 # the sketch's makeup gain

# --- firmware pieces -------------------------------------------------------
TABLE = np.tanh(2.5 * np.linspace(-1, 1, 257)).astype(np.float32).astype(np.float64)


def shape(x):
    """The sketch's shape(): clamp to +/-1, then a linearly interpolated lookup."""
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
    """The sketch's output stage: scale, clamp, truncate toward zero."""
    return np.clip(v * 32767.0, -32768, 32767).astype(np.int16) / 32768.0


def naive(x, g, headroom=1.0, quantise=True):
    y = headroom * shape(g * x)
    return to_int16(y) if quantise else y


def decimator_output(x, g):
    """The oversampled path up to, but not including, the output stage."""
    up = np.zeros(len(x) * L); up[::L] = x
    up = signal.lfilter(H, 1.0, up) * L          # == the polyphase loop
    # the sketch filters after pushing all 8 new samples, so each output is
    # the filter state at oversampled index 8n + 7
    return signal.lfilter(H, 1.0, shape(g * up))[L - 1::L]


def oversampled(x, g, headroom=1.0, quantise=True):
    """headroom=1.0 is the oversampler as first built: the makeup gain sits
    downstream, after the int16 clamp. headroom=MAKEUP applies it inside the
    object, ahead of the clamp. quantise=False skips the int16 stage."""
    y = headroom * decimator_output(x, g)
    return to_int16(y) if quantise else y


# Two 192-tap linear-phase FIRs at 8x (191 samples), less the 7-sample offset
# of the decimation phase: exactly 23 base-rate samples.
OS_DELAY = ((len(H) - 1) - (L - 1)) / L


def reference(x, g, R=64):
    """The same curve at 64x the sample rate, then back down. Its own aliases
    start above 1.4 MHz, so below 15 kHz it is the alias-free output."""
    up = signal.resample_poly(x, R, 1, window=("kaiser", 12.0))
    return signal.resample_poly(shape(g * up), 1, R, window=("kaiser", 12.0))


def delay(x, d):
    """Delay by d samples (an FFT phase ramp, so d may be fractional)."""
    n = len(x); k = np.fft.rfftfreq(n)
    return np.fft.irfft(np.fft.rfft(x) * np.exp(-2j * np.pi * k * d), n)


NCOH = 441 * 74              # coherent analysis length: bins are 100/74 Hz apart
M5K = 3700                   # 5 kHz on that grid


def usb_sine(m, amp=0.13, seconds=2):
    """A sine on bin m of the NCOH grid, as int16 samples (what USB delivers)."""
    n = np.arange(int(FS * seconds))
    return np.round(amp * 32768 * np.sin(2 * np.pi * m * n / NCOH)) / 32768.0


def coherent_error_db(y, m, fmax=None):
    """Error power over wanted power for a sine input on bin m, exactly.

    Wanted = bins at multiples of m (the true harmonics below Nyquist). Error
    = every other bin: aliases, and the int16 stage's rounding. With fmax,
    both are counted below fmax only.
    """
    c = len(y) // 2
    Y = np.abs(np.fft.rfft(y[c - NCOH // 2:c - NCOH // 2 + NCOH])) ** 2
    Y[0] = 0
    legit = np.zeros(len(Y), bool)
    legit[np.arange(m, len(Y), m)] = True
    band = np.ones(len(Y), bool) if fmax is None else np.fft.rfftfreq(NCOH, 1 / FS) < fmax
    return 10 * np.log10(Y[band & ~legit].sum() / Y[band & legit].sum())


def sine_alias_db(y):
    """coherent_error_db for the 5 kHz test tone, over the whole band."""
    return coherent_error_db(y, M5K)


def spec(x, n=1 << 15):
    c = len(x) // 2
    seg = x[c - n // 2:c + n // 2] * np.hanning(n)
    X = np.abs(np.fft.rfft(seg)) / (n / 4)
    return np.fft.rfftfreq(n, 1 / FS), 20 * np.log10(X + 1e-12)


def fold(f):
    """Where a component at f lands after sampling at FS."""
    f %= FS
    return FS - f if f > FS / 2 else f


if __name__ == "__main__":
    plt.rcParams.update({"font.family": "serif", "font.size": 8,
                         "axes.grid": True, "grid.alpha": 0.3})

    # ---------- anti-alias filter ----------------------------------------
    w, Hw = signal.freqz(H, worN=1 << 15, fs=FS * L)
    fig, ax = plt.subplots(figsize=(3.4, 1.7))
    ax.plot(w / 1e3, 20 * np.log10(np.abs(Hw) + 1e-12), lw=0.8, color="k")
    for f0 in [15, 25, 35, 45]:
        ax.axvline(f0, ls=":", lw=0.6, color="tab:red" if f0 > 20 else "tab:green")
    ax.set(xlim=(0, 60), ylim=(-130, 5), xlabel="frequency (kHz)", ylabel="|H| (dB)")
    fig.tight_layout(); fig.savefig(FIGS / "aa_filter.png", dpi=300); plt.close(fig)

    # ---------- 5 kHz sine at the level of the hardware drive test --------
    f0, amp, g = 5000.0, 0.13, 30.5
    x = usb_sine(M5K, amp)
    paths = [("(a) naive: tanh at 44.1 kHz", naive(x, g)),
             ("(b) 8x oversampled, gain after the clamp", oversampled(x, g)),
             ("(c) 8x oversampled, gain before the clamp", oversampled(x, g, MAKEUP))]
    fig, axs = plt.subplots(3, 1, figsize=(3.4, 3.5), sharex=True)
    D = []
    for ax, (title, y) in zip(axs, paths):
        f, d = spec(y); d -= d.max(); D.append(d)
        ax.plot(f / 1e3, d, lw=0.6, color="k")
        ax.set(ylim=(-140, 8), ylabel="dBc", title=title)
    rows = []
    for h in range(3, 16, 2):
        i = np.argmin(np.abs(f - fold(h * f0)))
        lv = [d[max(0, i - 3):i + 4].max() for d in D]
        rows.append((h, h * f0, fold(h * f0), *lv))
        axs[0].annotate(f"{h}f", (fold(h * f0) / 1e3, lv[0]), fontsize=6, ha="center",
                        color="tab:red" if h * f0 > FS / 2 else "tab:green",
                        xytext=(0, 2), textcoords="offset points")
    axs[2].set_xlabel("frequency (kHz)")
    fig.tight_layout(); fig.savefig(FIGS / "drive_sine5k.png", dpi=300); plt.close(fig)

    print(f"=== 5 kHz sine, amplitude {amp}, drive {g} ===")
    print(f"{'harm':>5s} {'true Hz':>8s} {'lands':>7s} {'naive':>8s} {'after':>8s} {'before':>8s}  (dBc)")
    for h, ft, land, a, b, c in rows:
        print(f"{h:4d}f {ft:8.0f} {land:7.0f} {a:8.1f} {b:8.1f} {c:8.1f}")

    # ---------- sweep the drive -------------------------------------------
    drives = [1, 2, 4, 8, 16, 30.5]
    xf = amp * np.sin(2 * np.pi * M5K * np.arange(FS * 2) / NCOH)    # same tone, not rounded
    print("\n=== 5 kHz sine: error / wanted power (dB); decimator output peak (x full scale) ===")
    print(f"{'drive':>6s} {'naive':>8s} {'after':>8s} {'before':>8s} {'before, no int16':>17s} {'peak':>7s}")
    res = []
    for gd in drives:
        v = (sine_alias_db(naive(x, gd)), sine_alias_db(oversampled(x, gd)),
             sine_alias_db(oversampled(x, gd, MAKEUP)),
             sine_alias_db(oversampled(xf, gd, MAKEUP, quantise=False)),
             np.abs(decimator_output(x, gd)[4096:]).max())
        res.append(v)
        print(f"{gd:6.1f} {v[0]:8.1f} {v[1]:8.1f} {v[2]:8.1f} {v[3]:17.1f} {v[4]:7.3f}")
    res = np.array(res)

    # ---------- sweep the input frequency at full drive -------------------
    # Harmonics between 22.05 and 25 kHz sit in the filter's transition band
    # and fold to 19.1-22.05 kHz, so the band it protects is 0-19.1 kHz.
    FMAX = 19100.0
    ms = [61, 122, 247, 489, 977, 1850, 3700]
    print(f"\n=== drive {g}: error / wanted power below {FMAX/1e3:.1f} kHz (dB), by input frequency ===")
    print(f"{'Hz':>8s} {'naive':>8s} {'after':>8s} {'before':>8s} {'before, whole band':>19s}")
    swp = []
    for m in ms:
        xs = usb_sine(m, amp)
        yb = oversampled(xs, g, MAKEUP)
        v = (m * FS / NCOH, coherent_error_db(naive(xs, g), m, FMAX),
             coherent_error_db(oversampled(xs, g), m, FMAX),
             coherent_error_db(yb, m, FMAX), coherent_error_db(yb, m))
        swp.append(v)
        print(f"{v[0]:8.1f} {v[1]:8.1f} {v[2]:8.1f} {v[3]:8.1f} {v[4]:19.1f}")
    swp = np.array(swp)

    fig, ax = plt.subplots(figsize=(3.4, 2.0))
    style = [("-o", "naive (44.1 kHz)"), (":^", "8x, gain after clamp"), ("--s", "8x, gain before clamp")]
    for k, (st, lab) in enumerate(style):
        ax.semilogx(drives, res[:, k], st, ms=3, lw=0.8, color="k", label=lab)
    ax.set(xlabel="drive gain g", ylabel="error / wanted power (dB)", ylim=(-128, 0))
    ax.set_xticks(drives); ax.set_xticklabels([f"{d:g}" for d in drives])
    ax.minorticks_off()
    ax.legend(fontsize=6, loc="lower right")
    fig.tight_layout(); fig.savefig(FIGS / "drive_sweep.png", dpi=300); plt.close(fig)

    # ---------- cost ------------------------------------------------------
    macs = L * (len(H) // L) + len(H)
    print(f"\noversampled path: {macs} multiply-accumulates per output sample "
          f"= {macs * FS / 1e6:.1f} M per second")
