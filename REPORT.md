# Report requirements and plan

Due **18 December**, one report per team, submitted on CourseWorks.

**The submitted report is [`report/report.pdf`](report/report.pdf).** It covers
the tuner and the oversampled drive. The plan further down was the starting
outline: its lowpass and bitcrusher figures depend on captures in
`recordings/`, which are not in the repository, so they are not in the report.

## Course guidelines (verbatim)

> **Report format and length:** There is no required template or format. Aim for
> approximately four pages for the main body of the report, including figures.
> References and a code appendix do not count toward this limit. Code hosted in
> a GitHub repository also does not count.
>
> **Report content:** Clearly present the problem, explain your proposed
> solution, show your results, and include conclusions and discussion. Address
> limitations and interesting observations. If you are reproducing or extending
> an existing method, distinguish the original work from your contributions.
>
> **Presentation:** There will be no in-class or recorded presentation. Only the
> report is required.
>
> **Submission:** Submit one report per team on CourseWorks by December 18.
>
> **Data and code:** If possible, make your data and scripts available so that
> your results can be reproduced. A notebook would work well, either included
> with the submission or linked through a GitHub repository. If including the
> dataset is impractical, provide download instructions or a download script.
>
> **Team contributions:** There is no need to include a statement describing
> what each team member did.
>
> The goal is a clear, focused report that helps the reader understand what you
> investigated, how you approached it, and what you learned.

## What satisfies "data and code"

This repo. `tools/make_test_signals.py` regenerates every synthetic stimulus
deterministically, `tools/design_filters.py` regenerates the anti-alias FIR,
and `tools/analyze.py` reproduces every number in the report from the captures
in `recordings/`. Link it; it does not count against the four pages.

## Figure budget

Four pages including figures is tight. Four figures and one table is about
half the space, which is the right balance.

| # | Figure | Source |
| --- | --- | --- |
| 1 | Measured \|H(f)\| at three cutoffs vs `freqz` theory | `analyze.lowpass()` |
| 2 | Naive drive spectrum, folded harmonics labelled by origin | `analyze.drive()` |
| 3 | Naive vs 8x oversampled, same axes | `analyze.drive()` on the `os_*` captures |
| 4 | SQNR vs word length, against 6.02N + 1.76 | `analyze.bitcrush()` |
| T1 | DFS-predicted vs measured harmonic levels | `analyze.dfs_harmonics()` |

## Mapping results onto the required content

- **Problem.** Real-time audio effects on a microcontroller. A memoryless
  nonlinearity generates harmonics without bound, but the system samples at
  44.1 kHz, so anything above 22.05 kHz folds back as inharmonic content.
- **Solution.** Build the effects on a Teensy 4.1, measure each against a
  closed-form prediction, then fix the aliasing by oversampling 8x, applying
  the nonlinearity there, and decimating through a designed anti-alias filter.
- **Results.** Cutoffs within 3% and roll-off within 0.1 dB/octave of the
  2nd-order prediction; nine harmonics predicted by DFS and measured to within
  1.1 dB; 6.02 dB/bit confirmed; folded partials removed while the legitimate
  third harmonic is untouched.
- **Limitations.** The measurement chain's own noise floor is ~55 dB, so bit
  depths above ~9 are indistinguishable. The chirp cannot measure the 5 kHz
  filter's stopband slope because the sweep only reaches 20 kHz in its final
  instant. Measured SQNR sits ~14 dB below theory, partly a sub-full-scale
  stimulus and probably also truncation rather than rounding — untested.
- **Interesting observations.** A log chirp is non-stationary, so Welch PSD
  ripples by a few dB and the pattern depends on where each recording started;
  it does not cancel in a ratio and appeared as a non-physical +3 dB passband
  bump until smoothed. Quantisation error stops being noise-like at low word
  lengths and becomes harmonic. The aliasing is audible, not just visible: a
  5 kHz input produces a 900 Hz tone.

## Prior work vs our contribution

Prior work, to be cited, not claimed: windowed-FIR design (Kaiser), the
Butterworth/biquad cascade, SQNR = 6.02N + 1.76 dB, waveshaping distortion,
and oversampling as the standard remedy for nonlinearity aliasing. The Teensy
Audio Library supplies the biquad, bitcrusher and naive waveshaper blocks.

Ours: the oversampled waveshaper object, the filter design for it, the
measurement methodology, and the DFS-based prediction of harmonic levels and
their fold destinations, validated against measurement.
