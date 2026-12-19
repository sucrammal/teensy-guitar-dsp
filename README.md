# teensy-guitar-dsp

Real-time guitar audio DSP on a Teensy 4.1, built up one layer at a time.
EE DSP final project — Marcus Lam, Shawn Kathuria.

**Report:** [`report/report.pdf`](report/report.pdf). Every number in it is
printed by a script in `tools/`; see [Reproducing the report](#reproducing-the-report).

Audio goes in and out over **USB audio**: the Mac plays into the Teensy, the
Teensy processes it, and the Mac records the return. No analog hardware, so
every experiment is reproducible and the before/after files are bit-clean.

## Hardware

| Item | Notes |
| --- | --- |
| Teensy 4.1 | USB supplies power, firmware, serial and audio — one cable |
| 10k potentiometer | Live parameter control. GND / wiper→pin 14 (A0) / **3.3V** |
| microSD (optional) | Unused so far; the Mac holds the audio files |

**3.3V only.** Teensy 4.x pins are not 5V tolerant — never wire the pot to VIN.

## Setup

1. Arduino IDE 2.x (2.3.10+ recommended; 1.8.x is unsupported on macOS).
2. Settings → Additional boards manager URLs:
   `https://www.pjrc.com/teensy/package_teensy_index.json`
3. Boards Manager → search `teensy` → Install.
4. Tools → Board: **Teensy 4.1**
5. Tools → USB Type: **Serial + MIDI + Audio** (plain `Audio` works but kills
   the serial monitor, where the pot and CPU readouts go)

## Running

Upload `passthrough/passthrough.ino`, then:

- System Settings → Sound → Output → Teensy
- Audacity: input = Teensy, output = speakers, Software Playthrough on,
  project rate 44100, export 16-bit WAV

**Confirm it works:** the serial monitor should show `pot` sweeping 0.000→1.000
as you turn the knob, and the audio return should track the knob with no
crackle. At gain 1.0 a working passthrough is indistinguishable from a dead
one, so always check the knob.

## Results in brief

**Tuner** (`tuner/`). Three pitch estimators run on the same input: FFT peak,
parabolic interpolation of the FFT peak, and time-domain autocorrelation (ACF).

| | Sine tones on the Teensy (median error) | Guitar clip |
| --- | --- | --- |
| A. FFT peak | 121 cents, up to 279 | — |
| B. Parabolic | 5.0 cents | locks onto the 2nd harmonic of the low strings |
| C. ACF | 1.0 cent | within 5 cents on 98% of 1056 frames (sign fixed) |

Python ports of the estimators (`tools/tuner_model.py`) predict the Teensy's
logged readings to within 2 cents. That comparison exposed a sign error in the
ACF's parabolic refinement (`bestLag - offset` instead of `bestLag + offset`),
which explains the 4-5 cent flat readings logged on B3 and E4. It is fixed in
`tuner/tuner.ino`. **The logs in `logs/` were taken before the fix.**

![octave error before and after](figs/tuner_octave.png)

**Drive** (`drive_os/`). The same tanh curve run naively at 44.1 kHz and 8x
oversampled through a 192-tap Kaiser FIR. For a 5 kHz sine at full drive:

| Path | Serial mode | Error / wanted power |
| --- | --- | --- |
| Naive | `1` | -12.5 dB |
| 8x, makeup gain after the output clamp (as first built) | `2` | -24.7 dB |
| 8x, makeup gain before the clamp | `3` | -78.7 dB |

The first oversampler gained only 12 dB because the decimation filter
overshoots a near-square wave to 1.17x full scale, and the int16 clamp at the
end of `update()` clipped it at 44.1 kHz. Mode 3 applies the makeup gain
inside the object, ahead of the clamp. Modes 0-2 are unchanged.

![spectra](figs/drive_sine5k.png)
![error vs drive](figs/drive_sweep.png)

### Measured on hardware, and not

- **On the Teensy:** the tuner logs in `logs/` (sine tones, before the sign
  fix), including the octave-error before/after.
- **Guitar clip:** `audio/baseline.wav` is the audio of a guitar-tuning video
  from YouTube (standard tuning, each open string played four times):
  ["Perfect Guitar Tuner (E Standard = E A D G B E)"](https://youtu.be/DxkMQvmKZaM)
  by 187Guitarplayer.
- **Modelled:** everything about the drive, and the tuner on the guitar clip.
  `tools/simulate_drive.py` follows `drive_os.ino` step for step, and
  `tools/host_test/` compiles the sketch itself on a PC and checks the model
  against it: never more than 1 LSB apart.
- **Not yet done:** neither fix (ACF sign, drive mode 3) has been re-captured
  on the board. The `recordings/` folder that `tools/analyze.py` reads
  (lowpass, bitcrusher and drive captures) is not in the repository.

## Reproducing the report

```bash
pip install -r requirements.txt
bash tools/reproduce.sh          # runs everything below, writes results/ and figs/
```

| Script | Produces |
| --- | --- |
| `tools/analyze_tuner.py` | Table 1, columns A-C (from `logs/`) |
| `tools/tuner_model.py` | Table 1, last column; the sign-error check |
| `tools/tuner_figs.py` | Fig. 1; octave-error rates; audio CPU peak |
| `tools/guitar_real.py` | Table 2, Fig. 2, drive on the guitar clip (`audio/baseline.wav`) |
| `tools/design_filters.py` | `drive_os/aa_filter.h` and its ripple / attenuation |
| `tools/simulate_drive.py` | Figs. 3-5 and every drive number |
| `tools/host_test/run.py` | compiles `drive_os.ino` with `g++`, compares with the model |

The printed output of each is kept in `results/`, so the numbers can be read
without running anything. `report/report.tex` builds with `pdflatex` from
inside `report/`.

## Layers

- [x] **0** — USB passthrough, pot-controlled gain, CPU/memory readout
- [x] **1a** — Effect bench (`effects/`): clean, biquad lowpass, bitcrusher,
      soft-clip drive. Switch over serial (`0`-`3`), pot sweeps the parameter.
      Mode 2 reduces bit depth only; set `crusher.sampleRate()` below 44100 for
      a naive (unfiltered) decimator.
- [x] **1** — Tuner (`tuner/`). A 1024-pt FFT gives 43 Hz bins but low E is
      82.4 Hz, so plain peak-picking cannot work. Compares peak-picking,
      parabolic interpolation and autocorrelation with an octave-error rule.
      Prints CSV over serial; `logs/` holds one capture per open string.
- [x] **2+3** — Distortion and decimation (`drive_os/`). Same tanh curve run
      naively at 44.1 kHz vs 8x oversampled, switchable over serial (`1`-`3`),
      so the only variable is the rate the nonlinearity runs at. Anti-alias FIR
      is designed by `tools/design_filters.py` (192-tap Kaiser, flat to 15 kHz,
      at least 73 dB down from 25 kHz).
- [ ] **4** — Delay / comb filter, then modulated delay (chorus, flanger) with
      fractional-delay interpolation.
- [ ] **5** — Cabinet sim by convolution. Direct FIR vs FFT overlap-add, with
      `AudioProcessorUsageMax()` turning N² vs N log N into a measured curve
      against the 2.9 ms budget per 128-sample block.

Candidates after that: bitcrusher (SQNR vs word length), auto-wah
(envelope-driven SVF), octave-up (rectification), ring mod, compressor.

## Conventions

- One fixed test clip for every experiment, so spectra are comparable.
- Record the Teensy return per setting; analyse offline in numpy/scipy.
- Write down what the output should be before measuring it. Both bugs above
  were found that way.

## Compile without the IDE

Arduino IDE 2.x bundles `arduino-cli`. Checking a sketch compiles is faster
than clicking Verify:

```bash
CLI="/Applications/Arduino IDE.app/Contents/Resources/app/lib/backend/resources/arduino-cli"
"$CLI" compile --fqbn teensy:avr:teensy41:usb=serialmidiaudio effects
```

Avoid naming an audio object `select`: it collides with POSIX `select()`,
which the Teensy core pulls in, and the error points at every `AudioConnection`
instead of the declaration.
