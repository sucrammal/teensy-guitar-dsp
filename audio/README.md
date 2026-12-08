# audio/

Committed so results reproduce. Regenerate the synthetic ones with
`python tools/make_test_signals.py` (they are deterministic; the noise is seeded).

| File | Used for | Why this signal |
| --- | --- | --- |
| `sine_1k.wav` | bitcrush SQNR, drive harmonics | One clean tone, so everything else in the spectrum is the effect's doing |
| `sine_5k.wav` | **aliasing demo** | tanh harmonics at 15k/25k/35k/45k; all but 15k fold back, to 19.1k, 9.1k and 900 Hz — none a multiple of 5k |
| `chirp_20_20k.wav` | filter magnitude response | Output envelope traces \|H(f)\| directly |
| `noise_white.wav` | filter response, noise floor | PSD(out)/PSD(in), no sweep-rate artefacts |
| `twotone_5k_6k.wav` | intermodulation | Nonlinearity makes products at 1k and 11k that neither tone contains |
| `baseline.wav` | the musical demo | Four plucks, electric guitar, standard tuning, captured at unity gain |

Captures go in `recordings/` (gitignored). Name them `<signal>_<mode>_<param>.wav`,
e.g. `sine5k_drive_30x.wav`.

## Capture protocol

Set macOS output volume to **100% and never touch it again** — on USB audio the
system slider scales the samples before they reach the Teensy, so changing it
mid-experiment silently rescales your results.
