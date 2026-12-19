"""Python ports of tuner.ino's three pitch estimators, checked against the Teensy.

    python tools/tuner_model.py

The ports follow the sketch line by line, including the sign with which the
ACF applies its parabolic refinement (ACF_SIGN_AS_WRITTEN). Feeding them pure
sines at the six open-string frequencies predicts what the Teensy logged in
logs/tuner_*.csv, so the ports can stand in for the hardware when a different
input (the guitar recording) or a changed line (the sign) is tried.
"""
import pathlib, numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
LOGS = ROOT / "logs"
FS = 44100.0
NFFT, NACF = 1024, 2048
LAG_MIN, LAG_MAX = 98, 630          # 450 Hz .. 70 Hz
OCTAVE_TOL = 0.85
ACF_SIGN_AS_WRITTEN = -1            # tuner.ino: FS / (bestLag - parabolicOffset(...))
ACF_SIGN_FIXED = +1                 # the vertex is at bestLag + offset
STRINGS = {82.41: "E2", 110.00: "A2", 146.83: "D3",
           196.00: "G3", 246.94: "B3", 329.63: "E4"}
_HANN = 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(NFFT) / NFFT)


def cents(f, ref):
    return 1200.0 * np.log2(f / ref)


def parabolic_offset(a, b, c):
    """Vertex of the parabola through (-1, a), (0, b), (1, c), as in the sketch."""
    den = a - 2.0 * b + c
    if abs(den) < 1e-12:
        return 0.0
    d = 0.5 * (a - c) / den
    return 0.0 if (d > 1.0 or d < -1.0) else d


def fft_estimates(frame):
    """Methods A and B: peak bin, and parabolic interpolation in dB."""
    X = np.abs(np.fft.rfft(frame[:NFFT] * _HANN))
    k = 2 + int(np.argmax(X[2:NFFT // 2 - 1]))          # the sketch skips DC and bin 1
    a, b, c = (20.0 * np.log10(X[k + i] + 1e-12) for i in (-1, 0, 1))
    return k * FS / NFFT, (k + parabolic_offset(a, b, c)) * FS / NFFT


def acf(frame):
    """Unbiased autocorrelation r[0 .. LAG_MAX+1] of one NACF-sample frame."""
    x = np.asarray(frame[:NACF], dtype=np.float64)
    return np.array([np.dot(x[:NACF - l], x[l:]) / (NACF - l) for l in range(LAG_MAX + 2)])


def acf_estimate(frame, sign=ACF_SIGN_AS_WRITTEN, octave_rule=True):
    """Method C. sign=-1 is the sketch as logged, +1 the corrected refinement."""
    r = acf(frame)
    best = LAG_MIN + int(np.argmax(r[LAG_MIN:LAG_MAX + 1]))
    if best <= LAG_MIN or best >= LAG_MAX:
        return 0.0
    if octave_rule:
        for lag in range(LAG_MIN + 1, best):
            if r[lag] > OCTAVE_TOL * r[best] and r[lag] >= r[lag - 1] and r[lag] >= r[lag + 1]:
                best = lag
                break
    return FS / (best + sign * parabolic_offset(r[best - 1], r[best], r[best + 1]))


def logged_medians(path):
    """Median of each logged estimator, first 10% dropped (previous tone ringing)."""
    rows = []
    for line in path.read_text().splitlines():
        p = line.strip().split(",")
        if len(p) == 6 and p[0].isdigit():
            rows.append([float(v) for v in p[1:4]])
    d = np.array(rows)
    d = d[len(d) // 10:]
    return [float(np.median(d[:, m][d[:, m] > 1])) for m in range(3)]


def predict(f, trials=400, seed=0):
    """Median estimates for a full-scale-ish int16 sine at f over random phases."""
    rng = np.random.default_rng(seed)
    out = {"A": [], "B": [], "C": [], "Cfix": []}
    n = np.arange(NACF)
    for _ in range(trials):
        x = np.round(0.8 * 32767 * np.sin(2 * np.pi * f * n / FS + rng.uniform(0, 2 * np.pi))) / 32768.0
        a, b = fft_estimates(x)
        out["A"].append(a); out["B"].append(b)
        out["C"].append(acf_estimate(x, ACF_SIGN_AS_WRITTEN))
        out["Cfix"].append(acf_estimate(x, ACF_SIGN_FIXED))
    return {k: float(np.median(v)) for k, v in out.items()}


if __name__ == "__main__":
    print("Sine at each open-string frequency: Teensy log vs Python port (cents from true)\n")
    print(f"{'note':>4s} {'true':>7s} | {'A log':>7s} {'A port':>7s} | {'B log':>6s} {'B port':>7s} | "
          f"{'C log':>6s} {'C port':>7s} | {'C port, sign fixed':>19s}")
    worst = 0.0
    fixed = []
    for f, name in STRINGS.items():
        la, lb, lc = logged_medians(LOGS / f"tuner_{f:.2f}.csv")
        p = predict(f)
        worst = max(worst, abs(cents(lb, f) - cents(p["B"], f)), abs(cents(lc, f) - cents(p["C"], f)))
        fixed.append(abs(cents(p["Cfix"], f)))
        print(f"{name:>4s} {f:7.2f} | {cents(la, f):+7.0f} {cents(p['A'], f):+7.0f} | "
              f"{cents(lb, f):+6.1f} {cents(p['B'], f):+7.1f} | "
              f"{cents(lc, f):+6.1f} {cents(p['C'], f):+7.1f} | {cents(p['Cfix'], f):+19.1f}")
    print(f"\nlargest log-vs-port difference (B and C): {worst:.1f} cents")
    print(f"ACF with the refinement sign fixed: worst {max(fixed):.1f} cents")
