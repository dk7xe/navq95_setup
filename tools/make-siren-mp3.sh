#!/usr/bin/env bash
# Creates a siren sound: a tone that rises and falls between 450 and 1500 Hz,
# four times 4 s. Needs ffmpeg.
#   make-siren-mp3.sh [output.mp3]
set -euo pipefail

out="${1:-siren.mp3}"
# Frequency 975 - 525*cos(2*PI*t/4); the phase is its integral, so there are no
# clicks. Amplitude 0.65 leaves headroom for DIGITAL_LEVEL above 0 dB.
wave="0.65*sin(2*PI*975*t-2100*sin(2*PI*t/4))"

ffmpeg -nostdin -loglevel error -y -f lavfi -i "aevalsrc='$wave':s=48000:d=16" \
  -af "afade=t=in:d=0.05,afade=t=out:st=15.8:d=0.2" \
  -ac 2 -c:a libmp3lame -b:a 128k "$out"
echo "Written: $out"
