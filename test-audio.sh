#!/usr/bin/env bash
# Plays a 440 Hz tone, left then right. Run on the board.
#   ./test-audio.sh          through PipeWire (normal application path)
#   ./test-audio.sh --alsa   directly on the codec, bypassing PipeWire
set -euo pipefail

device=pipewire
[ "${1:-}" = "--alsa" ] && device=plughw:CARD=wm8962audionavq

speaker-test -D "$device" -c 2 -t sine -f 440 -l 1
