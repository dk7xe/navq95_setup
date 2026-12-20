#!/usr/bin/env bash
# Installs ~/audio/bootup.sh and the audio-bootup.service unit that runs it at boot.
# SYSTEMD_DIR can point elsewhere for testing; systemctl is then not called.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
src="$here/files/boot-audio"
base="$HOME/audio"
default_dir=/etc/systemd/system
systemd_dir="${SYSTEMD_DIR:-$default_dir}"
unit="$systemd_dir/audio-bootup.service"

live() { [ "$systemd_dir" = "$default_dir" ]; }
as_root() { if live; then sudo "$@"; else "$@"; fi; }

# The unit was first called bootup.service; remove that one if it is ours.
remove_old_unit() {
  local old="$systemd_dir/bootup.service"
  { [ -e "$old" ] && grep -qF "$base/bootup.sh" "$old"; } || return 0
  if live; then sudo systemctl disable bootup.service; fi
  as_root rm "$old"
  if live; then sudo systemctl daemon-reload; fi
  echo "Removed the former bootup.service."
}

apply() {
  remove_old_unit
  mkdir -p "$base/audiofiles"
  install -m 0755 "$src/bootup.sh" "$base/bootup.sh"

  # Audio files shipped with the repository; files already on the board are kept.
  local f
  for f in "$src"/audiofiles/*.mp3; do
    [ -e "$f" ] || continue
    [ -e "$base/audiofiles/$(basename "$f")" ] || cp "$f" "$base/audiofiles/"
  done

  sed -e "s|@USER@|$(id -un)|" -e "s|@AUDIO_DIR@|$base|" "$src/audio-bootup.service" > "$base/audio-bootup.service"

  if cmp -s "$base/audio-bootup.service" "$unit" && { ! live || systemctl is-enabled -q audio-bootup.service; }; then
    rm "$base/audio-bootup.service"
    echo "Service already installed and enabled."
  else
    # Move the unit file into the systemd directory.
    as_root install -m 0644 "$base/audio-bootup.service" "$unit"
    rm "$base/audio-bootup.service"
    if live; then
      sudo systemctl daemon-reload
      sudo systemctl enable audio-bootup.service
    fi
    echo "Installed $unit"
  fi

  [ -f "$base/audiofiles/bootup.mp3" ] || echo "Note: $base/audiofiles/bootup.mp3 is missing; nothing will be played."
}

revert() {
  remove_old_unit
  if [ -e "$unit" ]; then
    if live; then sudo systemctl disable audio-bootup.service; fi
    as_root rm "$unit"
    if live; then sudo systemctl daemon-reload; fi
  fi
  rm -f "$base/bootup.sh"
  echo "Boot sound removed (audio files are kept)."
}

status() {
  [ -f "$base/bootup.sh" ] && echo "Script: $base/bootup.sh" || echo "Script: missing"
  [ -f "$unit" ] && echo "Unit: $unit" || echo "Unit: missing"
  if live; then echo "Enabled: $(systemctl is-enabled audio-bootup.service 2>/dev/null || true)"; fi
  [ -f "$base/audiofiles/bootup.mp3" ] && echo "Sound: present" || echo "Sound: bootup.mp3 missing"
}

case "${1:-}" in
  install) apply ;;
  uninstall) revert ;;
  status) status ;;
  *) echo "Usage: $0 install|status|uninstall" >&2; exit 2 ;;
esac
