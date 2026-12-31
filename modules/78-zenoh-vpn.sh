#!/usr/bin/env bash
# Zenoh over the VPN: the Zenoh router of the board also connects to a router in
# the VPN, so ROS 2 topics reach other machines connected to that router. The
# router address is asked here (or taken from ZENOH_ROUTER) and is stored only
# on the board. The annotated camera image is limited to ZENOH_IMAGE_HZ
# messages per second on the VPN link.
#
#   bash modules/78-zenoh-vpn.sh install|status|uninstall
set -euo pipefail

vpn_if=wg0
# A router installed by another project wins, as in 35-ros2.sh.
unit=zenoh-router-standalone.service
systemctl cat "$unit" >/dev/null 2>&1 || unit=ros2-zenoh-router.service
dropin=/etc/systemd/system/$unit.d/20-navq95-zenoh-vpn.conf
marker="# navq95_setup: zenoh-vpn"

setting() { sed -n "s/^# $1=//p" "$dropin" 2>/dev/null || true; }

apply() {
  if ! systemctl cat "$unit" >/dev/null 2>&1; then
    echo "No Zenoh router service, nothing changed."
    return 0
  fi
  local router="${ZENOH_ROUTER:-}" hz="${ZENOH_IMAGE_HZ:-}"
  if [ -e "$dropin" ]; then
    [ -n "$router" ] || router="$(setting router)"
    [ -n "$hz" ] || hz="$(setting image_hz)"
  elif [ -z "$router" ] && [ -t 0 ]; then
    read -r -p "Zenoh router in the VPN, e.g. 10.8.0.1:7447, IPv6 in brackets (empty: skip): " router
  fi
  if [ -z "$router" ]; then
    echo "Zenoh over the VPN not configured. Run in a terminal:"
    echo "  bash $(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/78-zenoh-vpn.sh install"
    return 0
  fi
  hz="${hz:-2}"
  local ep='^([A-Za-z0-9.-]+|\[[0-9A-Fa-f:]+\]):[0-9]{1,5}$'
  [[ $router =~ $ep ]] || { echo "Invalid router address: $router (host:port)" >&2; exit 1; }
  [[ $hz =~ ^[0-9]{1,2}(\.[0-9]+)?$ ]] || { echo "Invalid image rate: $hz" >&2; exit 1; }

  # Key expressions of rmw_zenoh start with the domain ID, hence the '*'.
  local override="connect/endpoints=[\"tcp/$router\"]"
  override+=";downsampling=[{interfaces:[\"$vpn_if\"],flows:[\"egress\"],messages:[\"put\"],"
  override+="rules:[{key_expr:\"*/neutron/out/image/compressed/**\",freq:$hz}]}]"
  local tmp
  tmp="$(mktemp)"
  printf '%s\n' "$marker" "# router=$router" "# image_hz=$hz" "[Service]" \
    "Environment='ZENOH_CONFIG_OVERRIDE=$override'" > "$tmp"
  if cmp -s "$tmp" "$dropin"; then
    rm -f "$tmp"
    echo "Kept: router $router, image $hz Hz"
    return 0
  fi
  sudo mkdir -p "$(dirname "$dropin")"
  sudo install -m 0644 "$tmp" "$dropin"
  rm -f "$tmp"
  sudo systemctl daemon-reload
  sudo systemctl restart "$unit"
  echo "Zenoh router connects to $router, image limited to $hz Hz."
}

revert() {
  if [ -e "$dropin" ]; then
    sudo rm "$dropin"
    sudo systemctl daemon-reload
    sudo systemctl restart "$unit"
  fi
  echo "Zenoh over the VPN removed."
}

status() {
  if [ -e "$dropin" ]; then
    echo "Zenoh over VPN: router $(setting router), image $(setting image_hz) Hz ($unit: $(systemctl is-active "$unit" || true))"
  else
    echo "Zenoh over VPN: not configured"
  fi
}

case "${1:-}" in
  install) apply ;;
  uninstall) revert ;;
  status) status ;;
  *) echo "Usage: $0 install|status|uninstall" >&2; exit 2 ;;
esac
