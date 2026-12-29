#!/usr/bin/env bash
# WireGuard VPN client: interface wg0, started by vpn-bootup.service. The board
# kernel has no WireGuard module, so wg-quick falls back to wireguard-go.
# The private key is made on the board. Address, server key and endpoint are
# asked here (or taken from VPN_ADDRESS, VPN_SERVER_KEY, VPN_ENDPOINT) and are
# stored only on the board.
#
#   bash modules/70-vpn.sh install|status|uninstall
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
src="$here/files/vpn"
wg_dir=/etc/wireguard
conf="$wg_dir/wg0.conf"
key="$wg_dir/wg0.key"
service=vpn-bootup.service
unit="/etc/systemd/system/$service"
marker="# navq95_setup: vpn"

# Asks for the settings and writes the configuration. Returns 1 if skipped.
configure() {
  local public address="${VPN_ADDRESS:-}" server="${VPN_SERVER_KEY:-}" endpoint="${VPN_ENDPOINT:-}"
  public="$(sudo cat "$key" | wg pubkey)"
  echo "Public key of this board (add it on the VPN server):"
  echo "  $public"
  if [ -t 0 ]; then
    [ -n "$address" ] || read -r -p "VPN address of this board, e.g. 10.8.0.3/32, fd00:db8::3/128 (empty: skip): " address
    [ -n "$address" ] || return 1
    [ -n "$server" ] || read -r -p "Public key of the server: " server
    [ -n "$endpoint" ] || read -r -p "Endpoint of the server (host:port): " endpoint
  fi
  [ -n "$address" ] && [ -n "$server" ] && [ -n "$endpoint" ] || return 1

  # One IPv4 address, optionally also one IPv6 address, separated by a comma.
  local ip4='^([0-9]{1,3}\.){3}[0-9]{1,3}(/32)?$'
  local ip6='^[0-9A-Fa-f]*:[0-9A-Fa-f:]*(/128)?$'
  local part addresses="" allowed=""
  for part in ${address//,/ }; do
    if [[ $part =~ $ip4 ]]; then
      part="${part%/32}"
      addresses+="${addresses:+, }$part/32"
      allowed+="${allowed:+, }${part%.*}.0/24"
    elif [[ $part =~ $ip6 && $part == *::* ]]; then
      part="${part%/128}"
      addresses+="${addresses:+, }$part/128"
      allowed+="${allowed:+, }${part%::*}::/64"
    else
      echo "Invalid address: $part (IPv6 in the short form prefix::N)" >&2; exit 1
    fi
  done
  allowed="${VPN_ALLOWED:-$allowed}"
  [[ $server =~ ^[A-Za-z0-9+/]{43}=$ ]] || { echo "Invalid server public key." >&2; exit 1; }
  # host:port, IPv6 addresses in brackets
  local ep='^([A-Za-z0-9.-]+|\[[0-9A-Fa-f:]+\]):[0-9]{1,5}$'
  [[ $endpoint =~ $ep ]] || { echo "Invalid endpoint: $endpoint" >&2; exit 1; }

  # Written through stdin, so the private key never appears in a process list.
  printf '%s\n' "$marker" "[Interface]" "Address = $addresses" \
    "PrivateKey = $(sudo cat "$key")" "" "[Peer]" "PublicKey = $server" \
    "Endpoint = $endpoint" "AllowedIPs = $allowed" "PersistentKeepalive = 25" |
    sudo install -m 0600 /dev/stdin "$conf"
}

wg_addresses() {
  ip -br addr show wg0 scope global 2>/dev/null | awk '{$1 = $2 = ""; print substr($0, 3)}' || true
}

apply() {
  if ! command -v wg >/dev/null || ! command -v wireguard-go >/dev/null; then
    sudo apt-get update
    # No recommends: they pull in a kernel module for another kernel.
    sudo apt-get install -y --no-install-recommends wireguard-tools wireguard-go
  fi
  if sudo test -e "$conf"; then
    if ! sudo grep -qxF "$marker" "$conf"; then
      echo "$conf was not made by this installer; VPN not changed."
      return 0
    fi
    echo "Configuration kept: $conf"
  else
    sudo install -d -m 0700 "$wg_dir"
    sudo test -s "$key" || sudo sh -c "umask 077; wg genkey > '$key'"
    if ! configure; then
      echo "VPN not configured. Run in a terminal:"
      echo "  bash $here/modules/70-vpn.sh install"
      return 0
    fi
  fi
  if ! cmp -s "$src/$service" "$unit"; then
    sudo install -m 0644 "$src/$service" "$unit"
    sudo systemctl daemon-reload
  fi
  sudo systemctl enable "$service"
  sudo systemctl restart "$service"
  echo "VPN addresses: $(wg_addresses)"
}

# Key and configuration stay, so a later install needs no new server entry.
revert() {
  if [ -e "$unit" ]; then
    sudo systemctl disable --now "$service"
    sudo rm "$unit"
    sudo systemctl daemon-reload
  fi
  echo "VPN service removed. Kept: $conf and $key"
}

status() {
  command -v wireguard-go >/dev/null && echo "wireguard-go: installed" || echo "wireguard-go: missing"
  if [ -f "$unit" ]; then
    echo "$service: $(systemctl is-enabled "$service" || true) / $(systemctl is-active "$service" || true)"
  else
    echo "$service: missing"
  fi
  local address
  address="$(wg_addresses)"
  echo "wg0: ${address:-down}"
}

case "${1:-}" in
  install) apply ;;
  uninstall) revert ;;
  status) status ;;
  *) echo "Usage: $0 install|status|uninstall" >&2; exit 2 ;;
esac
