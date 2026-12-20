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

# Play at a fixed level (the everyday mixer levels are much lower), then put the
# previous levels back. Raw values: Speaker 127 = +6 dB (maximum; 121 = 0 dB),
# Digital 101 = +3.75 dB (96 = 0 dB; higher clips the announcement).
speaker_level="${BOOT_SPEAKER_LEVEL:-127}"
digital_level="${BOOT_DIGITAL_LEVEL:-101}"

level() { amixer -c "$card" cget "name='$1'" | sed -n 's/^ *: values=//p'; }
set_level() { amixer -q -c "$card" cset "name='$1'" "$2"; }

old_speaker="$(level 'Speaker Volume')"
old_digital="$(level 'Digital Playback Volume')"
trap 'set_level "Speaker Volume" "$old_speaker"; set_level "Digital Playback Volume" "$old_digital"' EXIT

set_level 'Speaker Volume' "$speaker_level,$speaker_level"
set_level 'Digital Playback Volume' "$digital_level,$digital_level"

mpg123 -q -o alsa -a "$device" "$file"
