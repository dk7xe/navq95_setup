#!/usr/bin/env bash
# Creates the ROS 2 workspace ~/ros2_ws with its src directory.
set -euo pipefail

ws="$HOME/ros2_ws"

case "${1:-}" in
  install)
    mkdir -p "$ws/src"
    echo "Workspace ready: $ws"
    ;;
  uninstall)
    # Only empty directories are removed; sources and builds are never deleted.
    for dir in "$ws/src" "$ws"; do
      [ -d "$dir" ] || continue
      rmdir "$dir" 2>/dev/null || echo "Kept (not empty): $dir"
    done
    ;;
  status)
    if [ -d "$ws/src" ]; then echo "Present: $ws/src"; else echo "Missing: $ws/src"; fi
    ;;
  *) echo "Usage: $0 install|status|uninstall" >&2; exit 2 ;;
esac
