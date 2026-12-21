#!/usr/bin/env bash
# Plays a 440 Hz tone, left then right. Run on the board.
#   ./test-audio.sh                  through PipeWire (normal application path)
#   ./test-audio.sh --alsa           directly on the codec, bypassing PipeWire
#   ./test-audio.sh -v 30 [--alsa]   at 30 % instead of DEFAULT_VOLUME
set -euo pipefail

device=pipewire
DEFAULT_VOLUME=100
conf="$HOME/audio/audio.conf"
# shellcheck source=files/audio-config/audio.conf
[ -f "$conf" ] && . "$conf"
volume="$DEFAULT_VOLUME"

while [ $# -gt 0 ]; do
  case "$1" in
    --alsa) device=plughw:CARD=wm8962audionavq ;;
    -v) volume="${2:?-v needs a value}"; shift ;;
    *) echo "Usage: $0 [-v percent] [--alsa]" >&2; exit 2 ;;
  esac
  shift
done

# Right after a login the audio services may still be starting.
if [ "$device" = pipewire ]; then
  for _ in $(seq 15); do
    wpctl status | grep "Built-in Audio .*\[vol" >/dev/null && break
    sleep 1
  done
fi

# Use the common hardware levels from audio.conf.
if [ -x "$HOME/audio/apply-levels.sh" ]; then
  "$HOME/audio/apply-levels.sh"
fi

speaker-test -D "$device" -c 2 -t sine -f 440 -S "$volume" -l 1
