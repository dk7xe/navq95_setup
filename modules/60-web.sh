#!/usr/bin/env bash
# Password-protected web interface on https://<board> (port 443): ~/web and
# web-bootup.service. The password is asked here and stored only as a hash. Uses
# the board certificate of modules/15-certificate.sh.
#
#   bash modules/60-web.sh install                  # first time: asks the password
#   WEB_PASSWORD_RESET=yes bash modules/60-web.sh install   # set a new one
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
src="$here/files/web"
dir="$HOME/web"
env_file="$HOME/.config/navq95/ros2.env.sh"
service=web-bootup.service
unit="/etc/systemd/system/$service"
hash="$dir/password.hash"
tls="$HOME/.config/navq95/tls"            # made by modules/15-certificate.sh
cert="$tls/cert.pem"
key="$tls/key.pem"
export PYTHONDONTWRITEBYTECODE=1
mediamtx_config=/usr/local/etc/mediamtx.yml
begin="# >>> navq95_setup: web >>>"
end="# <<< navq95_setup: web <<<"
mavlink_config=/etc/mavlink-router/main.conf
helper=/usr/local/lib/navq95/mavlink_config.py
apply_path=navq95-mavlink-apply.path
apply_service=navq95-mavlink-apply.service
record_helper=/usr/local/lib/navq95/mediamtx_record.py
record_path=navq95-mediamtx-apply.path
record_service=navq95-mediamtx-apply.service

# Root helper that installs a mavlink-router configuration edited on the web
# page. The web service has no root rights: it drops a request file, a path unit
# picks it up, and a root-owned copy of mavlink_config.py checks and applies it.
install_mavlink_editor() {
  if [ ! -f "$mavlink_config" ]; then
    echo "No $mavlink_config: the mavlink-router page is read-only."
    return 0
  fi
  mkdir -p "$dir/mavlink"
  sudo install -D -m 0755 -o root -g root "$src/mavlink_config.py" "$helper"
  local u new changed=no
  for u in "$apply_path" "$apply_service"; do
    new="$dir/$u"
    sed -e "s|@DIR@|$dir|g" -e "s|@HELPER@|$helper|" "$src/$u" > "$new"
    if ! cmp -s "$new" "/etc/systemd/system/$u"; then
      sudo install -m 0644 "$new" "/etc/systemd/system/$u"
      changed=yes
    fi
    rm "$new"
  done
  if [ "$changed" = yes ]; then sudo systemctl daemon-reload; fi
  sudo systemctl enable "$apply_path"
  sudo systemctl restart "$apply_path"
  echo "mavlink-router editor installed."
}

# The configuration of mavlink-router and its backups stay.
remove_mavlink_editor() {
  if [ -e "/etc/systemd/system/$apply_path" ]; then
    sudo systemctl disable --now "$apply_path"
    sudo rm /etc/systemd/system/navq95-mavlink-apply.path
  fi
  if [ -e "/etc/systemd/system/$apply_service" ]; then
    sudo rm /etc/systemd/system/navq95-mavlink-apply.service
  fi
  if [ -e "$helper" ]; then
    sudo rm /usr/local/lib/navq95/mavlink_config.py
    sudo rmdir /usr/local/lib/navq95 2>/dev/null || true
  fi
  sudo systemctl daemon-reload
}

# Root helper for the recording settings of MediaMTX, built like the
# mavlink-router editor.
install_record_editor() {
  if [ ! -f "$mediamtx_config" ]; then
    return 0
  fi
  mkdir -p "$dir/mediamtx"
  sudo install -D -m 0755 -o root -g root "$src/mediamtx_record.py" "$record_helper"
  local u new changed=no
  for u in "$record_path" "$record_service"; do
    new="$dir/$u"
    sed -e "s|@DIR@|$dir|g" -e "s|@HELPER@|$record_helper|" -e "s|@USER@|$(id -un)|" "$src/$u" > "$new"
    if ! cmp -s "$new" "/etc/systemd/system/$u"; then
      sudo install -m 0644 "$new" "/etc/systemd/system/$u"
      changed=yes
    fi
    rm "$new"
  done
  if [ "$changed" = yes ]; then sudo systemctl daemon-reload; fi
  sudo systemctl enable "$record_path"
  sudo systemctl restart "$record_path"
  echo "Recording settings editor installed."
}

# The recording settings in mediamtx.yml and the recordings stay.
remove_record_editor() {
  if [ -e "/etc/systemd/system/$record_path" ]; then
    sudo systemctl disable --now "$record_path"
    sudo rm /etc/systemd/system/navq95-mediamtx-apply.path
  fi
  if [ -e "/etc/systemd/system/$record_service" ]; then
    sudo rm /etc/systemd/system/navq95-mediamtx-apply.service
  fi
  if [ -e "$record_helper" ]; then
    sudo rm /usr/local/lib/navq95/mediamtx_record.py
    sudo rmdir /usr/local/lib/navq95 2>/dev/null || true
  fi
}

# WebRTC of MediaMTX (port 8889, installed by navq95_vision) over HTTPS with
# the certificate of the board.
mediamtx_https() {
  local restart=no
  if [ ! -f "$mediamtx_config" ]; then
    echo "MediaMTX is not installed. Run this step again after installing navq95_vision."
    return 0
  fi
  if ! grep -qxF "$begin" "$mediamtx_config"; then
    if grep -Eq '^webrtc(Encryption|ServerKey|ServerCert):' "$mediamtx_config"; then
      echo "Warning: $mediamtx_config has its own WebRTC TLS settings; not changed." >&2
      return 0
    fi
    [ -e "$mediamtx_config.navq95-web.orig" ] || sudo cp -p "$mediamtx_config" "$mediamtx_config.navq95-web.orig"
    printf '\n%s\nwebrtcEncryption: true\nwebrtcServerKey: %s\nwebrtcServerCert: %s\n%s\n' \
      "$begin" "$key" "$cert" "$end" | sudo tee -a "$mediamtx_config" >/dev/null
    restart=yes
  fi
  if [ "$restart" = yes ]; then sudo systemctl restart mediamtx.service; fi
  echo "MediaMTX WebRTC: HTTPS on port 8889"
}

mediamtx_http() {
  { [ -f "$mediamtx_config" ] && grep -qxF "$begin" "$mediamtx_config"; } || return 0
  sudo sed -i "/^$begin\$/,/^$end\$/d" "$mediamtx_config"
  sudo systemctl restart mediamtx.service
  echo "MediaMTX WebRTC: back to HTTP"
}

apply() {
  [ -s "$cert" ] && [ -s "$key" ] || { echo "Certificate is missing (modules/15-certificate.sh)." >&2; exit 1; }
  [ -f "$env_file" ] || { echo "ROS environment is missing (modules/35-ros2.sh)." >&2; exit 1; }

  mkdir -p "$dir/static"
  install -m 0644 "$src"/*.py "$dir/"
  install -m 0644 "$here/files/log-upload/logupload_config.py" "$dir/"
  install -m 0644 "$src"/static/* "$dir/static/"
  if [ -e "$dir/web.conf" ]; then
    echo "Configuration kept: $dir/web.conf"
  else
    install -m 0644 "$src/web.conf" "$dir/web.conf"
  fi

  if [ ! -s "$hash" ] || [ "${WEB_PASSWORD_RESET:-}" = yes ]; then
    if [ -t 0 ]; then
      python3 "$dir/server.py" --dir "$dir" set-password
    elif [ ! -s "$hash" ]; then
      echo "No password set, web interface not started. Run in a terminal:"
      echo "  bash $here/modules/60-web.sh install"
      return 0
    fi
  fi

  local new="$dir/$service"
  sed -e "s|@USER@|$(id -un)|" -e "s|@ENV_FILE@|$env_file|" -e "s|@DIR@|$dir|g" \
    "$src/$service" > "$new"
  if ! cmp -s "$new" "$unit"; then
    sudo install -m 0644 "$new" "$unit"
    sudo systemctl daemon-reload
  fi
  rm "$new"
  install_mavlink_editor
  install_record_editor
  sudo systemctl enable "$service"
  sudo systemctl restart "$service"
  mediamtx_https
  echo "Web interface: https://$(hostname -s)"
}

revert() {
  if [ -e "$unit" ]; then
    sudo systemctl disable --now "$service"
    sudo rm "$unit"
    sudo systemctl daemon-reload
  fi
  remove_record_editor
  remove_mavlink_editor
  # MediaMTX first: it reads the certificate that is removed below.
  mediamtx_http
  # web.conf may have been edited and is kept; the password hash is removed.
  rm -f "$HOME/web/followme.py" "$HOME/web/server.py" "$HOME/web/ros_bridge.py" "$HOME/web/px4.py" \
    "$HOME/web/mavlink_config.py" "$HOME/web/password.hash" "$HOME/web/mavlink/request.conf" \
    "$HOME/web/px4_memory.py" "$HOME/web/rcswitch.py" "$HOME/web/system.py" "$HOME/web/network.py" "$HOME/web/audio.py" "$HOME/web/vision_model.py" "$HOME/web/logupload_config.py" "$HOME/web/mediamtx_record.py" "$HOME/web/mediamtx/request.json"
  if [ -d "$dir/mavlink" ]; then rmdir "$dir/mavlink" 2>/dev/null || true; fi
  if [ -d "$dir/mediamtx" ]; then rmdir "$dir/mediamtx" 2>/dev/null || true; fi
  local f
  for f in "$src"/static/*; do rm -f "$dir/static/$(basename "$f")"; done
  rm -rf "$dir/__pycache__"
  local d
  for d in "$dir/static" "$dir"; do
    [ -d "$d" ] && { rmdir "$d" 2>/dev/null || echo "Kept (not empty): $d"; }
  done
  echo "Web interface removed."
}

status() {
  [ -f "$dir/server.py" ] && echo "Server: $dir/server.py" || echo "Server: missing"
  [ -f "$dir/web.conf" ] && echo "Configuration: $dir/web.conf" || echo "Configuration: missing"
  [ -s "$hash" ] && echo "Password: set" || echo "Password: not set"
  if grep -qxF "$begin" "$mediamtx_config" 2>/dev/null; then echo "MediaMTX WebRTC: HTTPS"; else echo "MediaMTX WebRTC: not set to HTTPS"; fi
  if [ -f "$helper" ]; then
    echo "mavlink-router editor: $(systemctl is-active "$apply_path" || true)"
  else
    echo "mavlink-router editor: missing"
  fi
  if [ -f "$unit" ]; then
    echo "$service:$(systemctl is-enabled "$service" || true) / $(systemctl is-active "$service" || true)"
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
