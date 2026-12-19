// Layer 3: the same soft-clip curve, naive vs 8x oversampled.
//
// Serial:  0 clean   1 naive drive   2 oversampled drive
//          3 oversampled drive, makeup gain ahead of the output clamp
// Pot sets drive on every path, so 1 and 2 are a controlled comparison:
// identical curve, identical gain, the only difference is the rate the
// nonlinearity runs at.
//
// Mode 2 is the oversampler as first built. Its makeup gain sits after the
// object, so at high drive the decimator's overshoot (a band-limited square
// wave peaks near 1.17x full scale) reaches the int16 clamp in update(). That
// clamp is a hard clip at 44.1 kHz, and it aliases all over again. Mode 3
// applies the same gain inside the object, in float, ahead of the clamp.
// Modes 0-2 are unchanged, so earlier captures stay comparable.
// tools/simulate_drive.py measures all three; tools/host_test runs this file
// on a PC.
//
// Tools > Board: Teensy 4.1   USB Type: Serial + MIDI + Audio

#include <Audio.h>
#include "aa_filter.h"

const int   POT_PIN       = A0;
const float CONTROL_ALPHA = 0.02f;
const int   OS            = AA_L;            // 8
const int   NOS           = AUDIO_BLOCK_SAMPLES * OS;

// Ring buffers are masked, so they must be powers of two and at least as long
// as the history they hold.
const int XBUF = 32, XMASK = XBUF - 1;     // >= AA_PHASE_TAPS (24)
const int YBUF = 256, YMASK = YBUF - 1;    // >= AA_NTAPS (192)
static_assert((XBUF & XMASK) == 0 && XBUF >= AA_PHASE_TAPS, "XBUF");
static_assert((YBUF & YMASK) == 0 && YBUF >= AA_NTAPS, "YBUF");

static float shapeTable[257];
static inline float shape(float x) {
  // identical to the naive path's AudioEffectWaveshaper: clamp, then look up
  float xi = x < -1.0f ? -1.0f : (x > 1.0f ? 1.0f : x);
  float pos = (xi + 1.0f) * 128.0f;
  int   i   = (int)pos;
  if (i >= 256) return shapeTable[256];
  float frac = pos - i;
  return shapeTable[i] + frac * (shapeTable[i + 1] - shapeTable[i]);
}

// 8x oversampled waveshaper: interpolate -> distort at 352.8 kHz -> decimate.
// Harmonics up to the 35th now fit below the oversampled Nyquist, so they are
// generated correctly and then removed before they can fold.
class AudioEffectDriveOS : public AudioStream {
public:
  AudioEffectDriveOS() : AudioStream(1, inputQueueArray) {}

  // Drive must be applied INSIDE this object, in float, after interpolation.
  // An AudioAmplifier ahead of it works in int16 and saturates, so the
  // clipping would happen at 44.1 kHz and alias before oversampling could
  // help -- which makes both paths measure the same.
  void setDrive(float g) { drive = g; }

  // Gain applied in float just before the int16 clamp. 1.0 leaves the output
  // as it was; anything that keeps the decimator's overshoot under full scale
  // stops the clamp from clipping.
  void setOutputGain(float g) { outGain = g; }
  void setOversampling(bool on) { useOS = on; }

  void update() override {
    audio_block_t *block = receiveWritable(0);
    if (!block) return;
    const float g = drive;
    const float og = outGain;

    if (!useOS) {
      // Identical arithmetic at the base rate: the only variable between the
      // two modes is the sample rate the nonlinearity runs at.
      for (int n = 0; n < AUDIO_BLOCK_SAMPLES; n++) {
        float v = og * shape(g * block->data[n] * (1.0f / 32768.0f)) * 32767.0f;
        block->data[n] = v > 32767.0f ? 32767 : (v < -32768.0f ? -32768 : (int16_t)v);
      }
      transmit(block);
      release(block);
      return;
    }

    // --- polyphase interpolation by 8 ---
    static float up[NOS];
    for (int n = 0; n < AUDIO_BLOCK_SAMPLES; n++) {
      xHist[xPos] = block->data[n] * (1.0f / 32768.0f);
      xPos = (xPos + 1) & XMASK;
      for (int p = 0; p < OS; p++) {
        float acc = 0.0f;
        for (int k = 0; k < AA_PHASE_TAPS; k++)
          acc += aaCoeff[k * OS + p] * xHist[(xPos - 1 - k) & XMASK];
        up[n * OS + p] = acc * OS;   // zero-stuffing costs a factor of L
      }
    }

    // --- the nonlinearity, at 8x rate ---
    for (int i = 0; i < NOS; i++) up[i] = shape(g * up[i]);

    // --- decimation by 8: filter, then keep every 8th sample ---
    for (int n = 0; n < AUDIO_BLOCK_SAMPLES; n++) {
      for (int p = 0; p < OS; p++) {
        yHist[yPos] = up[n * OS + p];
        yPos = (yPos + 1) & YMASK;
      }
      float acc = 0.0f;
      for (int k = 0; k < AA_NTAPS; k++)
        acc += aaCoeff[k] * yHist[(yPos - 1 - k) & YMASK];
      float v = og * acc * 32767.0f;
      block->data[n] = v > 32767.0f ? 32767 : (v < -32768.0f ? -32768 : (int16_t)v);
    }

    transmit(block);
    release(block);
  }

private:
  audio_block_t *inputQueueArray[1];
  volatile float drive = 1.0f;
  volatile float outGain = 1.0f;
  volatile bool  useOS = true;
  float xHist[XBUF] = {0};
  float yHist[YBUF] = {0};
  int   xPos = 0, yPos = 0;
};

AudioInputUSB         usbIn;
AudioAmplifier        clean;
AudioEffectDriveOS    driveFx;
AudioAmplifier        makeup;
AudioMixer4           fxMix;
AudioOutputUSB        usbOut;

AudioConnection c0(usbIn, 0, clean, 0);
AudioConnection c1(usbIn, 0, driveFx, 0);
AudioConnection c2(driveFx, 0, makeup, 0);
AudioConnection m0(clean,  0, fxMix, 0);
AudioConnection m1(makeup, 0, fxMix, 1);
AudioConnection o0(fxMix, 0, usbOut, 0);
AudioConnection o1(fxMix, 0, usbOut, 1);

const char *MODE_NAME[4] = {"clean", "naive", "oversampled", "oversampled_fixed"};
const float MAKEUP = 0.4f;
int   mode = 0;
float potSmooth = 0.0f;
elapsedMicros sinceControl;
elapsedMillis sinceReport;

void setMode(int m) {
  mode = m;
  fxMix.gain(0, m == 0 ? 1.0f : 0.0f);
  fxMix.gain(1, m == 0 ? 0.0f : 1.0f);
  driveFx.setOversampling(m >= 2);
  // Mode 3 moves the makeup gain from the amplifier after the object to the
  // inside of it. Both change together so no block gets the gain twice or
  // not at all.
  AudioNoInterrupts();
  driveFx.setOutputGain(m == 3 ? MAKEUP : 1.0f);
  makeup.gain(m == 3 ? 1.0f : MAKEUP);
  AudioInterrupts();
}

void setup() {
  AudioMemory(40);
  analogReadResolution(12);
  potSmooth = analogRead(POT_PIN) / 4095.0f;
  for (int i = 0; i < 257; i++)
    shapeTable[i] = tanhf(2.5f * (-1.0f + 2.0f * i / 256.0f));
  setMode(0);
}

void loop() {
  if (Serial.available()) {
    int c = Serial.read();
    if (c >= '0' && c <= '3') setMode(c - '0');
  }
  if (sinceControl >= 1000) {
    sinceControl = 0;
    potSmooth += CONTROL_ALPHA * (analogRead(POT_PIN) / 4095.0f - potSmooth);
    clean.gain(potSmooth);
    driveFx.setDrive(0.5f + potSmooth * 30.0f);
  }
  if (sinceReport > 500) {
    sinceReport = 0;
    Serial.printf("[%s] drive_x %.1f  cpu %.2f%%  cpu_peak %.2f%%  blocks_peak %d\n",
                  MODE_NAME[mode], 0.5f + potSmooth * 30.0f,
                  AudioProcessorUsage(), AudioProcessorUsageMax(), AudioMemoryUsageMax());
  }
}
