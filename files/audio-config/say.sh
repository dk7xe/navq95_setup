#!/usr/bin/env bash
# Speaks a text with espeak-ng (offline).
#   say.sh [-v percent] [-l language] "text to speak"
# Without -v the volume is DEFAULT_VOLUME from audio.conf. Language: en-us, de, ...
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

usage() { echo "Usage: $0 [-v percent] [-l language] \"text\"" >&2; exit 2; }

volume=()
language=en-us
while getopts 'v:l:h' opt; do
  case "$opt" in
    v) volume=(-v "$OPTARG") ;;
    l) language="$OPTARG" ;;
    *) usage ;;
  esac
done
shift $((OPTIND - 1))
[ $# -ge 1 ] && [ -n "$*" ] || usage

# The speech is a temporary MP3 in audiofiles, played like every other file.
mp3="$(mktemp "$here/audiofiles/.say-XXXXXX.mp3")"
trap 'rm -f "$mp3"' EXIT

printf '%s' "$*" \
  | espeak-ng -v "$language" -s 150 --stdin --stdout \
  | ffmpeg -loglevel error -y -i pipe:0 -ar 48000 -c:a libmp3lame -b:a 128k "$mp3"

bash "$here/play.sh" ${volume[@]+"${volume[@]}"} "$mp3"
