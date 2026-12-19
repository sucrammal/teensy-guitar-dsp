// Runs drive_os.ino's AudioEffectDriveOS on a PC.
//
//   drive_host <mode 1|2|3> <drive> < in.s16 > out.s16
//
// stdin and stdout are raw mono int16 at 44.1 kHz. The sketch is included
// unmodified; Audio.h in this folder stands in for the Teensy library.
#include "Audio.h"
#include "../../drive_os/drive_os.ino"
#include <cstdlib>

int main(int argc, char **argv) {
  if (argc != 3) { fprintf(stderr, "usage: drive_host <mode> <drive>\n"); return 2; }
  setup();                       // builds the tanh table
  setMode(atoi(argv[1]));
  driveFx.setDrive((float)atof(argv[2]));
  audio_block_t in;
  while (fread(in.data, sizeof(int16_t), AUDIO_BLOCK_SAMPLES, stdin) == AUDIO_BLOCK_SAMPLES) {
    driveFx.pendingIn = &in;
    driveFx.sent = false;
    driveFx.update();
    if (driveFx.sent) fwrite(driveFx.out.data, sizeof(int16_t), AUDIO_BLOCK_SAMPLES, stdout);
  }
  return 0;
}
