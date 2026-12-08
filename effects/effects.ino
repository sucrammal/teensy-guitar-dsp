// Layer 1: effect test bench. Switch effects over serial, sweep the parameter
// with the pot, so a whole set of captures needs no re-uploads.
//
// Serial commands:  0 clean   1 lowpass   2 bitcrush   3 drive
// Pot sweeps the active effect's parameter (see paramLabel()).
//
// Tools > Board: Teensy 4.1   USB Type: Serial + MIDI + Audio
// Pot: GND / wiper -> pin 14 (A0) / 3.3V   -- 3.3V only, not 5V tolerant.

#include <Audio.h>

const int   POT_PIN       = A0;
const int   CONTROL_HZ    = 1000;
const float CONTROL_ALPHA = 0.02f;   // one-pole IIR, tau ~= 50 ms
const float PARAM_EPS     = 0.001f;  // don't recompute coefficients on ADC jitter

AudioInputUSB         usbIn;
AudioAmplifier        clean;
AudioFilterBiquad     lowpass;
AudioEffectBitcrusher crusher;
AudioAmplifier        driveAmp;      // gain into a fixed curve == drive control
AudioEffectWaveshaper shaper;
AudioAmplifier        makeup;
AudioMixer4           select;
AudioOutputUSB        usbOut;

// Guitar is mono, so process one channel and fan out at the end: half the CPU
// and the recorded WAV still opens as normal stereo.
AudioConnection c0(usbIn, 0, clean,    0);
AudioConnection c1(usbIn, 0, lowpass,  0);
AudioConnection c2(usbIn, 0, crusher,  0);
AudioConnection c3(usbIn, 0, driveAmp, 0);
AudioConnection c4(driveAmp, 0, shaper, 0);
AudioConnection c5(shaper,   0, makeup, 0);

AudioConnection m0(clean,   0, select, 0);
AudioConnection m1(lowpass, 0, select, 1);
AudioConnection m2(crusher, 0, select, 2);
AudioConnection m3(makeup,  0, select, 3);

AudioConnection o0(select, 0, usbOut, 0);
AudioConnection o1(select, 0, usbOut, 1);

const char *MODE_NAME[4] = {"clean", "lowpass", "bitcrush", "drive"};
int   mode      = 0;
float potSmooth = 0.0f;
float lastParam = -1.0f;
float shapeTable[257];

elapsedMicros sinceControl;
elapsedMillis sinceReport;

void setMode(int m) {
  mode = m;
  for (int i = 0; i < 4; i++) select.gain(i, i == m ? 1.0f : 0.0f);
  lastParam = -1.0f;  // force the new effect's parameter to be applied
}

void applyParam(float p) {
  switch (mode) {
    case 0:
      clean.gain(p);
      break;
    case 1:
      // exponential: pitch is logarithmic, so a linear sweep feels wrong
      lowpass.setLowpass(0, 20.0f * powf(1000.0f, p), 0.707f);
      break;
    case 2:
      crusher.bits(16 - (int)(p * 15.0f));   // 16 bits down to 1
      crusher.sampleRate(44100.0f);          // bit depth only; see README
      break;
    case 3:
      driveAmp.gain(0.5f + p * 30.0f);
      makeup.gain(0.4f);
      break;
  }
}

float paramValue(float p) {
  switch (mode) {
    case 1: return 20.0f * powf(1000.0f, p);
    case 2: return 16 - (int)(p * 15.0f);
    case 3: return 0.5f + p * 30.0f;
    default: return p;
  }
}

const char *paramLabel() {
  switch (mode) {
    case 1: return "cutoff_Hz";
    case 2: return "bits";
    case 3: return "drive_x";
    default: return "gain";
  }
}

void setup() {
  AudioMemory(20);
  analogReadResolution(12);
  potSmooth = analogRead(POT_PIN) / 4095.0f;

  // Fixed soft-clip curve. Drive comes from the gain feeding it, so the table
  // never has to be rebuilt while the audio interrupt is reading it.
  for (int i = 0; i < 257; i++) {
    float x = -1.0f + 2.0f * i / 256.0f;
    shapeTable[i] = tanhf(2.5f * x);
  }
  shaper.shape(shapeTable, 257);

  setMode(0);
}

void loop() {
  if (Serial.available()) {
    int c = Serial.read();
    if (c >= '0' && c <= '3') setMode(c - '0');
  }

  if (sinceControl >= 1000000 / CONTROL_HZ) {
    sinceControl = 0;
    potSmooth += CONTROL_ALPHA * (analogRead(POT_PIN) / 4095.0f - potSmooth);
    if (fabsf(potSmooth - lastParam) > PARAM_EPS) {
      lastParam = potSmooth;
      applyParam(potSmooth);
    }
  }

  if (sinceReport > 500) {
    sinceReport = 0;
    Serial.printf("[%s] %s %.1f  cpu %.2f%%  cpu_peak %.2f%%  blocks_peak %d\n",
                  MODE_NAME[mode], paramLabel(), paramValue(potSmooth),
                  AudioProcessorUsage(), AudioProcessorUsageMax(),
                  AudioMemoryUsageMax());
  }
}
