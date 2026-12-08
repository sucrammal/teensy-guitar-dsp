"""Accuracy of the three pitch estimators, in cents.

    python tools/analyze_tuner.py

Reads logs/tuner_<true_hz>.csv, as written by streaming the Teensy's serial
output. Error is reported in cents because pitch perception is logarithmic:
100 cents is one semitone, and about 5 cents is the threshold where a tuned
instrument starts to sound wrong.
"""
import pathlib, re, numpy as np

LOGS = pathlib.Path(__file__).resolve().parent.parent / "logs"
FS, NFFT = 44100.0, 1024
STRINGS = {82.41: "E2", 110.00: "A2", 146.83: "D3",
           196.00: "G3", 246.94: "B3", 329.63: "E4"}


def cents(meas, true):
    return 1200.0 * np.log2(meas / true)


def load(path):
    rows = []
    for line in path.read_text().splitlines():
        p = line.strip().split(",")
        if len(p) == 6 and p[0].isdigit():
            try:
                rows.append([float(v) for v in p[1:]])
            except ValueError:
                pass
    return np.array(rows) if rows else np.empty((0, 5))


if __name__ == "__main__":
    files = sorted(LOGS.glob("tuner_*.csv"),
                   key=lambda p: float(re.search(r"tuner_(\d+(?:\.\d+)?)", p.name).group(1)))
    if not files:
        raise SystemExit(f"no logs in {LOGS}")

    print(f"FFT bin width {FS/NFFT:.2f} Hz  "
          f"(a semitone at 82 Hz is {82.41*(2**(1/12)-1):.1f} Hz)\n")
    print(f"{'true':>8s} {'note':>4s} {'A fft_peak':>22s} {'B fft_parab':>22s} {'C acf':>22s}")
    print(f"{'':>13s}" + "   Hz      cents" * 3)
    summary = {0: [], 1: [], 2: []}
    for f in files:
        true = float(re.search(r"tuner_(\d+(?:\.\d+)?)", f.name).group(1))
        d = load(f)
        d = d[len(d) // 10:]          # drop the previous tone still ringing at capture start
        if not len(d):
            print(f"{true:8.2f}  -- no usable rows in {f.name}")
            continue
        line = f"{true:8.2f} {STRINGS.get(true,''):>4s}"
        for m in range(3):
            v = d[:, m]
            v = v[v > 1]                       # drop frames with no estimate
            if not len(v):
                line += f"{'--':>10s}{'':>11s}"
                continue
            med = np.median(v)
            c = cents(med, true)
            summary[m].append(abs(c))
            # An octave error is a different failure from imprecision, so count
            # it separately instead of letting it skew the median.
            oct_err = np.mean((np.abs(cents(v, true / 2)) < 50) |
                              (np.abs(cents(v, true * 2)) < 50))
            flag = f" !oct {oct_err:.0%}" if oct_err > 0.02 else ""
            line += f"{med:8.2f}{c:+9.0f}c{flag} "
        print(line)

    print()
    for m, name in enumerate(["A fft_peak", "B fft_parab", "C acf"]):
        s = summary[m]
        if s:
            print(f"  {name:12s} median |error| {np.median(s):7.1f} cents   "
                  f"worst {max(s):7.1f} cents")
