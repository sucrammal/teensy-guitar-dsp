# teensy-guitar-dsp

Real-time guitar audio DSP on a Teensy 4.1, built up one layer at a time.
EE DSP final project — Marcus Lam, Shawn.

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

## Layers

- [x] **0** — USB passthrough, pot-controlled gain, CPU/memory readout
- [x] **1a** — Effect bench (`effects/`): clean, biquad lowpass, bitcrusher,
      soft-clip drive. Switch over serial (`0`-`3`), pot sweeps the parameter.
      Mode 2 reduces bit depth only; set `crusher.sampleRate()` below 44100 for
      a naive (unfiltered) decimator — that is the Layer 3 "before" case.
- [ ] **1** — Tuner. A 1024-pt FFT gives 43 Hz bins but low E is 82.4 Hz, so
      plain peak-picking cannot work. Compare zero-pad + parabolic interp,
      autocorrelation/YIN, and harmonic product spectrum.
- [x] **2+3** — Distortion and decimation (`drive_os/`). Same tanh curve run
      naively at 44.1 kHz vs 8x oversampled, switchable over serial, so the
      only variable is the rate the nonlinearity runs at. Anti-alias FIR is
      designed by `tools/design_filters.py` (192-tap Kaiser, flat to 15 kHz,
      ~90 dB from 25 kHz). Simulation predicts the folded partials drop ~85 dB
      while the legitimate 15 kHz third harmonic is untouched.
- [ ] ~~**2+3** — old entry.~~ Waveshaping folds
      harmonics back below Nyquist; fix with 8x oversample → clip → decimating
      lowpass. The headline figure of the report.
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
