#!/usr/bin/env bash
# Plays MP3 files at a volume in percent.
#   play.sh [-v percent] file.mp3 [...]
# A name without "/" is taken from the audiofiles directory.
# Without -v the volume is DEFAULT_VOLUME from audio.conf.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
card="${AUDIO_CARD:-wm8962audionavq}"
DEFAULT_VOLUME=100
# shellcheck source=audio.conf
. "$here/audio.conf"

usage() { echo "Usage: $0 [-v percent] file.mp3 [...]" >&2; exit 2; }

volume="$DEFAULT_VOLUME"
while getopts 'v:h' opt; do
  case "$opt" in
    v) volume="$OPTARG" ;;
    *) usage ;;
  esac
done
shift $((OPTIND - 1))
[ $# -ge 1 ] || usage

if ! [[ "$volume" =~ ^[0-9]{1,3}$ ]] || [ "$((10#$volume))" -gt 100 ]; then
  echo "Volume must be 0 to 100 percent, got: $volume" >&2
  exit 2
fi

files=()
for f in "$@"; do
  case "$f" in
    */*) files+=("$f") ;;
    *) files+=("$here/audiofiles/$f") ;;
  esac
done

# After a login PipeWire holds the codec; without it (at boot) use ALSA directly.
if [ -n "${AUDIO_DEVICE:-}" ]; then
  device="$AUDIO_DEVICE"
elif [ -S "${XDG_RUNTIME_DIR:-/nonexistent}/pipewire-0" ]; then
  device=pipewire
  for _ in $(seq 15); do
    wpctl status | grep 'Built-in Audio .*\[vol' >/dev/null && break
    sleep 1
  done
else
  device="plughw:CARD=$card"
fi

# mpg123 scales the samples; 32768 is 100 %.
exec mpg123 -q -f "$((32768 * 10#$volume / 100))" -o alsa -a "$device" "${files[@]}"
