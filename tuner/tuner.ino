// Layer 1: guitar tuner -- three pitch estimators on the same input frame.
//
// A 1024-point FFT at 44.1 kHz has 43 Hz bins, but low E is 82.4 Hz and a
// semitone there is about 5 Hz. Peak-picking therefore CANNOT tune a guitar;
// that is the point of method A, and the reason B and C exist.
//
//   A  fft_peak    1024-pt FFT, bin of the maximum           (43.07 Hz steps)
//   B  fft_parab   same FFT, parabolic interpolation in dB   (sub-bin)
//   C  acf         2048-pt time-domain autocorrelation       (period, not bin)
//
// Serial prints CSV: millis,fft_peak,fft_parab,acf,cpu,cpu_peak
// Audio passes through unchanged, so you can hear what you are measuring.
//
// Tools > Board: Teensy 4.1   USB Type: Serial + MIDI + Audio

#include <Audio.h>

const float FS       = AUDIO_SAMPLE_RATE_EXACT;
const int   NFFT     = 1024;
const int   NACF     = 2048;            // ~46 ms: 3.8 periods of low E
const int   LAG_MIN  = 98;              // 450 Hz
const int   LAG_MAX  = 630;             // 70 Hz

AudioInputUSB        usbIn;
AudioAnalyzeFFT1024  fft1024;
AudioRecordQueue     queue;
AudioOutputUSB       usbOut;

AudioConnection c0(usbIn, 0, fft1024, 0);
AudioConnection c1(usbIn, 0, queue, 0);
AudioConnection c2(usbIn, 0, usbOut, 0);
AudioConnection c3(usbIn, 0, usbOut, 1);

static float buf[NACF];
static int   fill = 0;
static float fFft = 0, fParab = 0, fAcf = 0;
elapsedMillis sinceReport;

// Parabolic interpolation around a peak. Done on log magnitude because a
// windowed sinusoid's main lobe is near-parabolic in dB, not in amplitude.
static float parabolicOffset(float a, float b, float c) {
  float den = a - 2.0f * b + c;
  if (fabsf(den) < 1e-12f) return 0.0f;
  float d = 0.5f * (a - c) / den;
  return (d > 1.0f || d < -1.0f) ? 0.0f : d;
}

static void analyzeFFT() {
  int kMax = 1;
  float vMax = 0;
  for (int k = 2; k < NFFT / 2 - 1; k++) {       // skip DC and bin 1
    float v = fft1024.read(k);
    if (v > vMax) { vMax = v; kMax = k; }
  }
  if (vMax <= 0) return;
  fFft = kMax * FS / NFFT;

  const float eps = 1e-12f;
  float a = 20.0f * log10f(fft1024.read(kMax - 1) + eps);
  float b = 20.0f * log10f(vMax + eps);
  float c = 20.0f * log10f(fft1024.read(kMax + 1) + eps);
  fParab = (kMax + parabolicOffset(a, b, c)) * FS / NFFT;
}

static void analyzeACF() {
  // Unbiased normalisation: r[l] would otherwise fall off with lag simply
  // because fewer terms overlap, which biases the peak towards short lags
  // and causes octave errors.
  float r0 = 0;
  for (int n = 0; n < NACF; n++) r0 += buf[n] * buf[n];
  if (r0 < 1e-9f) { fAcf = 0; return; }

  float best = -1e30f;
  int   bestLag = 0;
  static float r[LAG_MAX + 2];
  for (int lag = LAG_MIN; lag <= LAG_MAX; lag++) {
    float acc = 0;
    const int m = NACF - lag;
    for (int n = 0; n < m; n++) acc += buf[n] * buf[n + lag];
    r[lag] = acc / m;
    if (r[lag] > best) { best = r[lag]; bestLag = lag; }
  }
  if (bestLag <= LAG_MIN || bestLag >= LAG_MAX) { fAcf = 0; return; }

  // Octave errors: r[] peaks at EVERY multiple of the period, and the 1/m
  // normalisation inflates long lags (fewer terms overlap there), so the
  // global maximum can land on twice the true period and report the pitch an
  // octave flat. Prefer the first peak that comes close to the best one.
  const float OCTAVE_TOL = 0.85f;
  for (int lag = LAG_MIN + 1; lag < bestLag; lag++) {
    if (r[lag] > OCTAVE_TOL * best && r[lag] >= r[lag - 1] && r[lag] >= r[lag + 1]) {
      bestLag = lag;
      break;
    }
  }
  // parabolicOffset() returns where the vertex sits relative to bestLag, so it
  // is ADDED, as analyzeFFT() does. This line subtracted it until
  // tools/tuner_model.py showed that the minus sign reproduces, to 0.1 cent,
  // the 4-5 cent flat readings logged on B3 and E4. The logs in logs/ were
  // taken before this fix.
  fAcf = FS / (bestLag + parabolicOffset(r[bestLag - 1], r[bestLag], r[bestLag + 1]));
}

void setup() {
  AudioMemory(60);
  fft1024.windowFunction(AudioWindowHanning1024);
  queue.begin();
}

void loop() {
  // Heavy work stays out of update(): the audio library runs that at
  // interrupt level every 2.9 ms, and the ACF takes longer than that.
  while (queue.available() > 0) {
    int16_t *blk = queue.readBuffer();
    for (int i = 0; i < AUDIO_BLOCK_SAMPLES && fill < NACF; i++)
      buf[fill++] = blk[i] * (1.0f / 32768.0f);
    queue.freeBuffer();
    if (fill >= NACF) {
      analyzeACF();
      fill = 0;
    }
  }
  if (fft1024.available()) analyzeFFT();

  if (sinceReport > 250) {
    sinceReport = 0;
    Serial.printf("%lu,%.2f,%.2f,%.2f,%.2f,%.2f\n", millis(),
                  fFft, fParab, fAcf,
                  AudioProcessorUsage(), AudioProcessorUsageMax());
  }
}
