#!/usr/bin/env bash
# Installs the common audio configuration ~/audio/audio.conf and applies it.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
src="$here/files/audio-config"
base="$HOME/audio"
wp_dir="$HOME/.config/wireplumber/main.lua.d"
wp_file="$wp_dir/51-navq95-volume.lua"

case "${1:-}" in
  install)
    mkdir -p "$base" "$wp_dir"
    # An existing audio.conf holds the user's values and is kept.
    [ -e "$base/audio.conf" ] || install -m 0644 "$src/audio.conf" "$base/audio.conf"
    install -m 0755 "$src/apply-levels.sh" "$base/apply-levels.sh"
    install -m 0755 "$src/play.sh" "$base/play.sh"
    install -m 0755 "$src/say.sh" "$base/say.sh"
    command -v espeak-ng >/dev/null || echo "Note: espeak-ng is missing (sudo apt install espeak-ng); say.sh will not work."
    # An audio.conf from an earlier version has no default volume yet.
    grep -q "^DEFAULT_VOLUME=" "$base/audio.conf" || printf "\n# Default playback volume in percent (0-100).\nDEFAULT_VOLUME=100\n" >> "$base/audio.conf"
    grep -q "^VOICE=" "$base/audio.conf" || printf "\n# Voice for say.sh, see espeak-ng --voices.\nVOICE=en-us\n" >> "$base/audio.conf"
    install -m 0644 "$src/51-navq95-volume.lua" "$wp_file"
    systemctl --user restart wireplumber
    for _ in $(seq 15); do
      wpctl status | grep 'Built-in Audio .*\[vol' >/dev/null && break
      sleep 1
    done
    # A volume stored earlier by WirePlumber would otherwise stay in effect.
    wpctl set-volume @DEFAULT_AUDIO_SINK@ 1.0
    bash "$base/apply-levels.sh"
    echo "Levels applied from $base/audio.conf"
    ;;
  uninstall)
    rm -f "$base/apply-levels.sh" "$base/play.sh" "$base/say.sh" "$wp_file"
    systemctl --user restart wireplumber
    echo "Removed (audio.conf is kept)."
    ;;
  status)
    if [ -f "$base/audio.conf" ]; then
      grep -E '^[A-Z_]+=' "$base/audio.conf"
    else
      echo "Missing: $base/audio.conf"
    fi
    ;;
  *) echo "Usage: $0 install|status|uninstall" >&2; exit 2 ;;
esac
