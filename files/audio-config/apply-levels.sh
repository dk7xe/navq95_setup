#!/usr/bin/env bash
# Sets the codec mixer to the levels in audio.conf (same directory).
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
card="${AUDIO_CARD:-wm8962audionavq}"
# shellcheck source=audio.conf
. "$here/audio.conf"

set_level() { amixer -q -c "$card" cset "name='$1'" "$2,$2"; }

set_level 'Speaker Volume' "$OUTPUT_LEVEL"
set_level 'Headphone Volume' "$OUTPUT_LEVEL"
set_level 'Digital Playback Volume' "$DIGITAL_LEVEL"
