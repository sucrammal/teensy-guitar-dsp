// Layer 0/0.5: USB-audio passthrough with a knob-controlled gain.
// Mac -> Teensy -> Mac. No analog audio hardware.
//
// Tools > Board    : Teensy 4.1
// Tools > USB Type : the option containing "Audio" (keep Serial for the monitor)
//
// Pot wiring (10k):  leg -> GND,  wiper -> pin 14 (A0),  leg -> 3.3V
// !! 3.3V, never VIN/5V: Teensy 4.x analog pins are NOT 5V tolerant.

#include <Audio.h>

const int   POT_PIN       = A0;
const int   CONTROL_HZ    = 1000;
const float CONTROL_ALPHA = 0.02f;  // one-pole IIR, tau ~= 1/(alpha*CONTROL_HZ) = 50 ms

AudioInputUSB   usbIn;
AudioAmplifier  ampL, ampR;
AudioOutputUSB  usbOut;

AudioConnection pc1(usbIn, 0, ampL, 0);
AudioConnection pc2(usbIn, 1, ampR, 0);
AudioConnection pc3(ampL, 0, usbOut, 0);
AudioConnection pc4(ampR, 0, usbOut, 1);

float potSmooth = 0.0f;
int   potRaw = 0;
elapsedMicros sinceControl;
elapsedMillis sinceReport;

void setup() {
  AudioMemory(12);
  analogReadResolution(12);
  potSmooth = analogRead(POT_PIN) / 4095.0f;  // start where the knob is, no jump on boot
}

void loop() {
  // Fixed-rate control tick: raw ADC jitter would otherwise zipper the gain,
  // and a fixed rate is what makes the filter's time constant well-defined.
  if (sinceControl >= 1000000 / CONTROL_HZ) {
    sinceControl = 0;
    potRaw = analogRead(POT_PIN);
    potSmooth += CONTROL_ALPHA * (potRaw / 4095.0f - potSmooth);
    ampL.gain(potSmooth);
    ampR.gain(potSmooth);
  }

  if (sinceReport > 500) {
    sinceReport = 0;
    // raw counts expose a floating pin: it drifts, a driven pin sits still
    Serial.printf("raw %4d  pot %.3f  cpu %.2f%%  cpu_peak %.2f%%  blocks_peak %d\n",
                  potRaw, potSmooth, AudioProcessorUsage(), AudioProcessorUsageMax(),
                  AudioMemoryUsageMax());
  }
}
