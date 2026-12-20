#!/usr/bin/env bash
# Plays audiofiles/bootup.mp3 at boot (started by audio-bootup.service).
# Plays directly on the codec: PipeWire only runs once a user has logged in.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
file="$here/audiofiles/bootup.mp3"
card="${AUDIO_CARD:-wm8962audionavq}"
device="${AUDIO_DEVICE:-plughw:CARD=$card}"

if [ ! -f "$file" ]; then
  echo "No boot sound: $file is missing."
  exit 0
fi

# The sound card can appear late during boot.
for _ in $(seq 30); do
  [ -e "/proc/asound/$card" ] && break
  sleep 1
done

amixer -q -c "$card" sset Speaker on

# Common levels for all outputs, see audio.conf.
AUDIO_CARD="$card" bash "$here/apply-levels.sh"

mpg123 -q -o alsa -a "$device" "$file"
