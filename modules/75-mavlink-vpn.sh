#!/usr/bin/env bash
# Second MAVLink destination: mavlink-router also sends by UDP to a server in
# the VPN. Adds a marked block to the mavlink-router configuration. Server and
# port are asked here (or taken from MAVLINK_SERVER, MAVLINK_PORT) and are
# stored only on the board.
#
#   bash modules/75-mavlink-vpn.sh install|status|uninstall
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
config=/etc/mavlink-router/main.conf
service=mavlink-router.service
begin="# >>> navq95_setup: mavlink-vpn >>>"
end="# <<< navq95_setup: mavlink-vpn <<<"

present() { grep -qxF "$begin" "$config" 2>/dev/null; }
block() { sed -n "/^$begin\$/,/^$end\$/p" "$config"; }
remove_block() { sudo sed -i "/^$begin\$/,/^$end\$/d" "$config"; }

apply() {
  if [ ! -f "$config" ]; then
    echo "No $config: mavlink-router is not installed, nothing changed."
    return 0
  fi
  local server="${MAVLINK_SERVER:-}" port="${MAVLINK_PORT:-}"
  if present && [ -z "$server$port" ]; then
    echo "Kept:"; block
    return 0
  fi
  if [ -t 0 ]; then
    [ -n "$server" ] || read -r -p "MAVLink server in the VPN, IPv6 in brackets (empty: skip): " server
    [ -n "$server" ] || return 0
    [ -n "$port" ] || read -r -p "UDP port on the server: " port
  fi
  if [ -z "$server" ] || [ -z "$port" ]; then
    echo "MAVLink over the VPN not configured. Run in a terminal:"
    echo "  bash $here/modules/75-mavlink-vpn.sh install"
    return 0
  fi
  local host='^([0-9]{1,3}(\.[0-9]{1,3}){3}|\[[0-9A-Fa-f:]+\])$'
  [[ $server =~ $host ]] || { echo "Invalid server address: $server" >&2; exit 1; }
  { [[ $port =~ ^[0-9]{1,5}$ ]] && [ "$port" -ge 1 ] && [ "$port" -le 65535 ]; } ||
    { echo "Invalid port: $port" >&2; exit 1; }

  [ -e "$config.navq95-vpn.orig" ] || sudo cp -p "$config" "$config.navq95-vpn.orig"
  if present; then remove_block; fi
  printf '%s\n' "$begin" "[UdpEndpoint vpn]" "Mode = Normal" "Address = $server" \
    "Port = $port" "$end" | sudo tee -a "$config" >/dev/null
  sudo systemctl restart "$service"
  echo "mavlink-router also sends to $server:$port (UDP)."
}

revert() {
  if present; then
    remove_block
    sudo systemctl restart "$service"
  fi
  echo "MAVLink over the VPN removed."
}

status() {
  if present; then block | grep -E '^(Address|Port) '; else echo "MAVLink over the VPN: not configured"; fi
  echo "$service: $(systemctl is-active "$service" || true)"
}

case "${1:-}" in
  install) apply ;;
  uninstall) revert ;;
  status) status ;;
  *) echo "Usage: $0 install|status|uninstall" >&2; exit 2 ;;
esac
