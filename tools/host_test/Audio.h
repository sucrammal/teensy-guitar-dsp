// Minimal stand-in for the Teensy Audio Library, so a sketch's AudioStream
// objects can be compiled and run on a PC. Only what drive_os.ino touches.
// See run.py.
#pragma once
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>

#define AUDIO_BLOCK_SAMPLES 128
#define AUDIO_SAMPLE_RATE_EXACT 44100.0f
#define A0 14

struct audio_block_t { int16_t data[AUDIO_BLOCK_SAMPLES]; };

// The harness hands each object one input block and collects what it transmits.
class AudioStream {
public:
  AudioStream(int, audio_block_t **) {}
  virtual ~AudioStream() {}
  virtual void update() = 0;
  audio_block_t *pendingIn = nullptr;
  audio_block_t  out;
  bool           sent = false;
protected:
  audio_block_t *receiveWritable(int = 0) { audio_block_t *b = pendingIn; pendingIn = nullptr; return b; }
  void transmit(audio_block_t *b, int = 0) { out = *b; sent = true; }
  void release(audio_block_t *) {}
};

struct AudioInputUSB {};
struct AudioOutputUSB {};
struct AudioAmplifier { float g = 1.0f; void gain(float v) { g = v; } };
struct AudioMixer4 { float g[4] = {1, 1, 1, 1}; void gain(int ch, float v) { g[ch] = v; } };
struct AudioConnection { template <class S, class D> AudioConnection(S &, int, D &, int) {} };

inline void  AudioMemory(int) {}
inline void  AudioNoInterrupts() {}
inline void  AudioInterrupts() {}
inline float AudioProcessorUsage() { return 0; }
inline float AudioProcessorUsageMax() { return 0; }
inline int   AudioMemoryUsageMax() { return 0; }
inline void  analogReadResolution(int) {}
inline int   analogRead(int) { return 0; }

struct elapsedMicros { unsigned long v = 0; operator unsigned long() const { return v; } elapsedMicros &operator=(unsigned long x) { v = x; return *this; } };
struct elapsedMillis { unsigned long v = 0; operator unsigned long() const { return v; } elapsedMillis &operator=(unsigned long x) { v = x; return *this; } };
struct SerialStub { int available() { return 0; } int read() { return -1; } template <class... A> void printf(const char *, A...) {} };
static SerialStub Serial;
