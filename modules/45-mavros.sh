#!/usr/bin/env bash
# MAVROS (ROS 2 access to PX4 over MAVLink), ~/mavros/mavros.sh to start it and
# the mavros-bootup.service unit that starts it at boot.
# Needs modules/35-ros2.sh and a running mavlink-router.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
dir="$HOME/mavros"
packages=(ros-jazzy-mavros ros-jazzy-mavros-extras)
geoid=/usr/share/GeographicLib/geoids/egm96-5.pgm
datasets=/opt/ros/jazzy/lib/mavros/install_geographiclib_datasets.sh
service=mavros-bootup.service
unit="/etc/systemd/system/$service"

installed() { dpkg-query -W -f='${Status}' "$1" 2>/dev/null | grep "ok installed" >/dev/null; }

case "${1:-}" in
  install)
    missing=()
    for p in "${packages[@]}"; do installed "$p" || missing+=("$p"); done
    if [ ${#missing[@]} -gt 0 ]; then
      sudo apt-get update
      sudo apt-get install -y "${missing[@]}"
    fi
    # MAVROS does not start without the geoid data. Downloaded by its own script.
    [ -f "$geoid" ] || sudo bash "$datasets"
    [ -f "$geoid" ] || { echo "GeographicLib data missing: $geoid" >&2; exit 1; }
    mkdir -p "$dir"
    install -m 0755 "$here/files/mavros/mavros.sh" "$dir/mavros.sh"

    new="$dir/$service"
    sed -e "s|@USER@|$(id -un)|" -e "s|@MAVROS_DIR@|$dir|" "$here/files/mavros/$service" > "$new"
    if ! cmp -s "$new" "$unit"; then
      sudo install -m 0644 "$new" "$unit"
      sudo systemctl daemon-reload
    fi
    rm "$new"
    sudo systemctl enable "$service"
    sudo systemctl restart "$service"
    echo "MAVROS started and enabled at boot ($service)."
    ;;
  uninstall)
    # Packages and data stay installed.
    if [ -e "$unit" ]; then
      sudo systemctl disable --now "$service"
      sudo rm "$unit"
      sudo systemctl daemon-reload
    fi
    rm -f "$dir/mavros.sh"
    [ -d "$dir" ] && { rmdir "$dir" 2>/dev/null || echo "Kept (not empty): $dir"; }
    ;;
  status)
    for p in "${packages[@]}"; do
      if installed "$p"; then echo "Installed: $p"; else echo "Missing: $p"; fi
    done
    if [ -f "$geoid" ]; then echo "Geoid data: present"; else echo "Geoid data: missing"; fi
    if [ -x "$dir/mavros.sh" ]; then echo "Script: $dir/mavros.sh"; else echo "Script: missing"; fi
    if [ -f "$unit" ]; then
      echo "$service: $(systemctl is-enabled "$service" || true) / $(systemctl is-active "$service" || true)"
    else
      echo "$service: missing"
    fi
    ;;
  *) echo "Usage: $0 install|status|uninstall" >&2; exit 2 ;;
esac
