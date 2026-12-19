"""Compile drive_os.ino on this machine and check the Python model against it.

    python tools/host_test/run.py        (needs g++)

Audio.h in this folder is a small stand-in for the Teensy Audio Library, so
the sketch's own update() runs here on the same int16 input the Teensy would
get over USB. Each mode's output is compared sample by sample with
tools/simulate_drive.py.
"""
import pathlib, subprocess, sys, tempfile, numpy as np
from scipy.io import wavfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE.parent))
import simulate_drive as sd

FS, BLOCK = 44100, 128


def build(tmp):
    exe = pathlib.Path(tmp) / "drive_host"
    subprocess.run(["g++", "-std=gnu++17", "-O2", "-Wall", "-Wextra", "-x", "c++",
                    str(HERE / "main.cpp"), "-I", str(HERE), "-o", str(exe)], check=True)
    return exe


def run(exe, mode, drive, x16):
    out = subprocess.run([str(exe), str(mode), repr(float(drive))],
                         input=x16.astype("<i2").tobytes(), stdout=subprocess.PIPE, check=True).stdout
    return np.frombuffer(out, dtype="<i2").astype(np.int64)


def model(mode, drive, x16):
    x = x16 / 32768.0
    y = {1: lambda: sd.naive(x, drive),
         2: lambda: sd.oversampled(x, drive),
         3: lambda: sd.oversampled(x, drive, sd.MAKEUP)}[mode]()
    return np.round(y * 32768.0).astype(np.int64)


if __name__ == "__main__":
    n = BLOCK * 690                                    # 2 s, whole blocks
    sine = np.round(0.13 * 32768 * np.sin(2 * np.pi * 5000 * np.arange(n) / FS)).astype(np.int16)
    fs, g = wavfile.read(ROOT / "audio" / "baseline.wav")
    guitar = g[int(4.89 * FS): int(4.89 * FS) + n, 0].astype(np.int16)

    with tempfile.TemporaryDirectory() as tmp:
        exe = build(tmp)
        print("drive_os.ino compiled for this machine with -Wall -Wextra\n")
        print(f"{'input':>8s} {'mode':>20s} {'drive':>6s} {'samples':>8s} {'identical':>10s} {'max diff':>9s}")
        worst = 0
        for name, x16 in [("sine 5k", sine), ("guitar", guitar)]:
            for mode, label in [(1, "naive"), (2, "8x, gain after clamp"), (3, "8x, gain before clamp")]:
                for drive in (4.0, 30.5):
                    a, b = run(exe, mode, drive, x16), model(mode, drive, x16)
                    assert len(a) == len(b) == n
                    d = np.abs(a - b)
                    worst = max(worst, d.max())
                    print(f"{name:>8s} {label:>20s} {drive:6.1f} {n:8d} {np.mean(d == 0):10.2%} {d.max():6d} LSB")
        print(f"\nlargest difference between the compiled sketch and the model: {worst} LSB of 16 bits")
        # the result that matters, taken from the sketch's own output
        for mode, label in [(1, "naive"), (2, "8x, gain after clamp"), (3, "8x, gain before clamp")]:
            y = run(exe, mode, 30.5, sine) / 32768.0
            print(f"compiled sketch, 5 kHz sine, drive 30.5, {label:>22s}: "
                  f"error/wanted {sd.sine_alias_db(y):6.1f} dB")
