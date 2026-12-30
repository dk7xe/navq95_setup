#!/usr/bin/env bash
# Upload of PX4 logs to a Flight Review server: ~/log_upload and
# log-upload-bootup.service. The settings are made on the web page
# (modules/60-web.sh) and stored in ~/.config/navq95/log_upload.json.
# Nothing is uploaded until the upload is enabled there.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
src="$here/files/log-upload"
dir="$HOME/log_upload"
env_file="$HOME/.config/navq95/ros2.env.sh"
config="$HOME/.config/navq95/log_upload.json"
service=log-upload-bootup.service
unit="/etc/systemd/system/$service"

apply() {
  [ -f "$env_file" ] || { echo "ROS environment is missing (modules/35-ros2.sh)." >&2; exit 1; }
  mkdir -p "$dir"
  install -m 0644 "$src"/*.py "$dir/"
  local new="$dir/$service"
  sed -e "s|@USER@|$(id -un)|" -e "s|@ENV_FILE@|$env_file|" -e "s|@DIR@|$dir|g" \
    "$src/$service" > "$new"
  if ! cmp -s "$new" "$unit"; then
    sudo install -m 0644 "$new" "$unit"
    sudo systemctl daemon-reload
  fi
  rm "$new"
  sudo systemctl enable "$service"
  sudo systemctl restart "$service"
  echo "Log upload installed. Set it up on the web page, \"Log upload\"."
}

# Settings, logs and backups stay.
revert() {
  if [ -e "$unit" ]; then
    sudo systemctl disable --now "$service"
    sudo rm /etc/systemd/system/log-upload-bootup.service
    sudo systemctl daemon-reload
  fi
  rm -f "$HOME/log_upload/log_upload.py" "$HOME/log_upload/uploader.py" \
    "$HOME/log_upload/flightreview.py" "$HOME/log_upload/logupload_config.py" \
    "$HOME/log_upload/state.json"
  if [ -d "$dir" ]; then rmdir "$dir" 2>/dev/null || echo "Kept (not empty): $dir"; fi
  echo "Log upload removed (settings kept: $config)."
}

status() {
  [ -f "$dir/log_upload.py" ] && echo "Program: $dir/log_upload.py" || echo "Program: missing"
  [ -f "$config" ] && echo "Settings: $config" || echo "Settings: none (upload disabled)"
  if [ -f "$unit" ]; then
    echo "$service: $(systemctl is-enabled "$service" || true) / $(systemctl is-active "$service" || true)"
  else
    echo "$service: missing"
  fi
}

case "${1:-}" in
  install) apply ;;
  uninstall) revert ;;
  status) status ;;
  *) echo "Usage: $0 install|status|uninstall" >&2; exit 2 ;;
esac
