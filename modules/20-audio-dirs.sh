#!/usr/bin/env bash
# Creates ~/audio/audiofiles for the user running the installer.
set -euo pipefail

base="$HOME/audio"
files="$base/audiofiles"

case "${1:-}" in
  install)
    mkdir -p "$files"
    echo "Directory ready: $files"
    ;;
  uninstall)
    # Only empty directories are removed; audio files are never deleted.
    for dir in "$files" "$base"; do
      [ -d "$dir" ] || continue
      rmdir "$dir" 2>/dev/null || echo "Kept (not empty): $dir"
    done
    ;;
  status)
    if [ -d "$files" ]; then echo "Present: $files"; else echo "Missing: $files"; fi
    ;;
  *) echo "Usage: $0 install|status|uninstall" >&2; exit 2 ;;
esac
