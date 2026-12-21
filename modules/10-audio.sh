#!/usr/bin/env bash
# Adds the speaker and headphone outputs to the MR-NavQ95 ALSA UCM profile.
# See "Audio output" in README.md. UCM_ROOT can point to a copy of the UCM tree for testing;
# services are then left alone.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
default_root=/usr/share/alsa/ucm2
ucm_root="${UCM_ROOT:-$default_root}"
target="$ucm_root/NXP/iMX95/MR-NAVQ95/HiFi.conf"
snippet="$here/files/audio/navq95-outputs.conf"
begin='# >>> navq95_setup: audio outputs >>>'
end='# <<< navq95_setup: audio outputs <<<'

as_root() {
  if [ -w "$target" ] && [ -w "$(dirname "$target")" ]; then "$@"; else sudo "$@"; fi
}

restart_audio() {
  [ "$ucm_root" = "$default_root" ] || return 0
  systemctl --user restart pipewire pipewire-pulse wireplumber
}

require_target() {
  [ -f "$target" ] || { echo "UCM profile not found: $target" >&2; exit 1; }
}

apply() {
  require_target
  local tmp
  tmp="$(mktemp)"
  # Current profile without our block, then the current block: this also updates
  # an older version of the block.
  sed "/^$begin\$/,/^$end\$/d" "$target" > "$tmp"
  if ! grep -qF "$begin" "$target"; then
    if grep -qE '^SectionDevice\."(Speaker|Headphones)"' "$target"; then
      echo "The image already defines an audio output; nothing changed."
      rm -f "$tmp"
      return 0
    fi
    [ -e "$target.orig" ] || as_root cp -p "$target" "$target.orig"
  fi
  cat "$snippet" >> "$tmp"
  if cmp -s "$tmp" "$target"; then
    echo "Already installed."
  else
    as_root install -m 0644 "$tmp" "$target"
    echo "Profile updated (backup: $target.orig)."
  fi
  rm -f "$tmp"
  restart_audio
}

revert() {
  require_target
  if ! grep -qF "$begin" "$target"; then
    echo "Not installed; nothing to remove."
    return 0
  fi
  local tmp
  tmp="$(mktemp)"
  sed "/^$begin\$/,/^$end\$/d" "$target" > "$tmp"
  as_root install -m 0644 "$tmp" "$target"
  rm -f "$tmp"
  restart_audio
  echo "Audio outputs removed."
}

status() {
  require_target
  if grep -qF "$begin" "$target"; then
    echo "Profile: patched by navq95_setup"
  else
    echo "Profile: not patched by navq95_setup"
  fi
  if [ "$ucm_root" = "$default_root" ]; then
    # Right after an SSH login the audio services are still starting and only
    # show "Dummy Output"; give them up to 15 s to find the card.
    for _ in $(seq 15); do
      wpctl status | grep 'Built-in Audio .*\[vol' >/dev/null && break
      sleep 1
    done
    wpctl status | sed -n '/^Audio/,/^Video/p' | sed -n '/Sinks:/,/Sources:/p'
  fi
}

case "${1:-}" in
  install) apply ;;
  uninstall) revert ;;
  status) status ;;
  *) echo "Usage: $0 install|status|uninstall" >&2; exit 2 ;;
esac
