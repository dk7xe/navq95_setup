#!/usr/bin/env bash
# Plays audiofiles/bootup.mp3 at boot (started by audio-bootup.service).
set -euo pipefail

# Volume of the boot sound in percent (0-100).
# Empty: use DEFAULT_VOLUME from audio.conf.
readonly BOOT_VOLUME="77"

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
file="$here/audiofiles/bootup.mp3"
card="${AUDIO_CARD:-wm8962audionavq}"

if [ ! -f "$file" ]; then
  echo "No boot sound: $file is missing."
  exit 0
fi

# The sound card can appear late during boot, and its device node gets the
# permissions of the audio group shortly after that: wait until it can be opened.
for _ in $(seq 30); do
  amixer -c "$card" info >/dev/null 2>&1 && break
  sleep 1
done

amixer -q -c "$card" sset Speaker on

# Hardware levels for all outputs, see audio.conf.
AUDIO_CARD="$card" bash "$here/apply-levels.sh"

exec bash "$here/play.sh" ${BOOT_VOLUME:+-v "$BOOT_VOLUME"} "$file"
