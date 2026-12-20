#!/usr/bin/env bash
# Plays a 440 Hz tone, left then right. Run on the board.
#   ./test-audio.sh          through PipeWire (normal application path)
#   ./test-audio.sh --alsa   directly on the codec, bypassing PipeWire
set -euo pipefail

device=pipewire
[ "${1:-}" = "--alsa" ] && device=plughw:CARD=wm8962audionavq

# Right after a login the audio services may still be starting.
if [ "$device" = pipewire ]; then
  for _ in $(seq 15); do
    wpctl status | grep -q "Built-in Audio .*\[vol" && break
    sleep 1
  done
fi

# Use the common levels from ~/audio/audio.conf.
if [ -x "$HOME/audio/apply-levels.sh" ]; then
  "$HOME/audio/apply-levels.sh"
fi

speaker-test -D "$device" -c 2 -t sine -f 440 -l 1
