"""The octave error in the Teensy's tuner logs, before and after the 85% rule.

    python tools/tuner_figs.py

Writes figs/tuner_octave.png and prints the octave-error rates and the audio
CPU load the Teensy reported.
"""
import pathlib, numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = pathlib.Path(__file__).resolve().parent.parent
LOGS, FIGS = ROOT / "logs", ROOT / "figs"; FIGS.mkdir(exist_ok=True)
D3 = 146.83


def load(name):
    d = np.loadtxt(LOGS / name, delimiter=",")
    d = d[len(d) // 10:]              # previous tone still ringing at capture start
    return (d[:, 0] - d[0, 0]) / 1000, d


if __name__ == "__main__":
    plt.rcParams.update({"font.family": "serif", "font.size": 8, "axes.grid": True, "grid.alpha": 0.3})
    fig, axs = plt.subplots(1, 2, figsize=(3.4, 1.9), sharey=True)
    for ax, name, title in [(axs[0], "before_octavefix_146.83.csv", "ACF, global max"),
                            (axs[1], "tuner_146.83.csv", "ACF, first strong peak")]:
        t, d = load(name)
        acf = d[:, 3]; m = acf > 1
        octave_low = np.mean(np.abs(1200 * np.log2(acf[m] / (D3 / 2))) < 50)
        print(f"{name}: ACF an octave low in {octave_low:.0%} of {m.sum()} frames")
        ax.plot(t[m], acf[m], ".", ms=2.5, color="k", label="C acf")
        ax.plot(t, d[:, 1], "-", lw=0.7, color="tab:red", label="A fft peak")
        ax.axhline(D3, ls="--", lw=0.6, color="tab:green")
        ax.axhline(D3 / 2, ls=":", lw=0.6, color="tab:gray")
        ax.set(title=title, xlabel="time (s)")
        ax.text(0.03, 0.05, f"octave errors: {octave_low:.0%}", transform=ax.transAxes, fontsize=6.5)
    axs[0].set_ylabel("estimate (Hz), D3 = 146.83")
    axs[0].set_ylim(60, 160)
    axs[1].legend(fontsize=6, loc="center right")
    fig.tight_layout(); fig.savefig(FIGS / "tuner_octave.png", dpi=300)
    print("wrote figs/tuner_octave.png")

    peak = max(np.loadtxt(p, delimiter=",")[:, 5].max() for p in LOGS.glob("*.csv"))
    print(f"audio update CPU, peak over all logs: {peak:.2f}% of a block period")
