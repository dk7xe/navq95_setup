#!/usr/bin/env bash
# Remote ID transmitter with operator ID, built from a fork of ARK's
# RemoteIDTransmitter, and the remote-id-bootup.service unit.
# Needs a running mavlink-router and internet access for the build.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
repo=https://github.com/dk7xe/RemoteIDTransmitter.git
commit=4b1ee1be0429f817611e32f5b968fa3e3bf4621a
mavsdk_deb=libmavsdk-dev_3.12.0_debian12_arm64.deb
mavsdk_url="https://github.com/mavlink/MAVSDK/releases/download/v3.12.0/$mavsdk_deb"
mavsdk_sha=dc19000c30ec38462216a8e58d73d6b243f70371407c3ff12158bb6f6e713aab
build="$HOME/rid-build"
dir="$HOME/remote-id"
config="$dir/config.toml"
old_config="$HOME/.config/ark/rid-transmitter/config.toml" # earlier location
service=remote-id-bootup.service
unit="/etc/systemd/system/$service"


# Yes or no: REMOTE_ID=yes|no, else ask, else keep the current state.
want_remote_id() {
  local answer default=no hint="y/N"
  if [ -e "$unit" ]; then default=yes hint="Y/n"; fi
  case "${REMOTE_ID:-}" in
    yes) return 0 ;;
    no) return 1 ;;
    "") ;;
    *) echo "REMOTE_ID must be yes or no" >&2; exit 2 ;;
  esac
  if [ -t 0 ]; then
    read -r -p "Enable Direct Remote ID (Bluetooth broadcast at every boot)? [$hint] " answer || answer=""
    case "$answer" in
      [yYjJ]*) return 0 ;;
      [nN]*) return 1 ;;
    esac
  fi
  [ "$default" = yes ]
}

config_value() { sed -n "s/^$1 *= *\"\(.*\)\".*/\1/p" "$config"; }

set_config_value() {
  if grep "^$1 *=" "$config" >/dev/null; then
    sed -i "s|^$1 *=.*|$1 = \"$2\"|" "$config"
  else
    printf '%s = "%s"\n' "$1" "$2" >> "$config"
  fi
}

# Ask for the values of this aircraft. Enter keeps the current one.
ask_values() {
  local value
  [ -t 0 ] || return 0
  while true; do
    read -r -p "Manufacturer code, exactly 4 of 0-9 A-Z without O and I [$(config_value manufacturer_code)]: " value || return 0
    [ -z "$value" ] && value="$(config_value manufacturer_code)"
    if [[ "$value" =~ ^[0-9A-HJ-NP-Z]{4}$ ]]; then set_config_value manufacturer_code "$value"; break; fi
    echo "Not a valid manufacturer code."
  done
  while true; do
    read -r -p "Serial number, 1-15 of 0-9 A-Z without O and I [$(config_value serial_number)]: " value || return 0
    [ -z "$value" ] && break
    if [[ "$value" =~ ^[0-9A-HJ-NP-Z]{1,15}$ ]]; then set_config_value serial_number "$value"; break; fi
    echo "Not a valid serial number."
  done
  while true; do
    read -r -p "Operator ID, without the secret part after '-' [$(config_value operator_id)]: " value || return 0
    [ -z "$value" ] && break
    value="${value%%-*}" # never store the secret characters
    if [[ "$value" =~ ^[0-9A-Za-z]{1,20}$ ]]; then set_config_value operator_id "$value"; break; fi
    echo "Not a valid operator ID."
  done
}

remove_autostart() {
  [ -e "$unit" ] || return 0
  sudo systemctl disable --now "$service"
  sudo rm "$unit"
  sudo systemctl daemon-reload
}

build_transmitter() {
  local root="$build/sysroot" lib="$build/sysroot/usr/lib/aarch64-linux-gnu"
  [ -f /usr/lib/libmavsdk.so.3 ] || { echo "MAVSDK 3 library missing on this image" >&2; exit 1; }
  mkdir -p "$build/dl" "$root" "$dir"
  # Headers only: unpacked into the home folder, nothing is installed.
  [ -f "$build/dl/$mavsdk_deb" ] || curl -sSfL -o "$build/dl/$mavsdk_deb" "$mavsdk_url"
  echo "$mavsdk_sha  $build/dl/$mavsdk_deb" | sha256sum -c --quiet
  compgen -G "$build/dl/libbluetooth-dev_*.deb" >/dev/null || (cd "$build/dl" && apt-get download libbluetooth-dev)
  for deb in "$build"/dl/*.deb; do dpkg -x "$deb" "$root"; done
  ln -sfn /lib/aarch64-linux-gnu/libbluetooth.so.3 "$lib/libbluetooth.so"

  [ -d "$build/fork/.git" ] || git clone -q "$repo" "$build/fork"
  git -C "$build/fork" fetch -q origin
  git -C "$build/fork" checkout -q "$commit"
  git -C "$build/fork" submodule update -q --init libraries/opendroneid-core-c
  # No RPATH: the binary gets capabilities and must not load from the home folder.
  PKG_CONFIG_SYSROOT_DIR="$root" PKG_CONFIG_LIBDIR="$lib/pkgconfig" \
    cmake -S "$build/fork" -B "$build/fork/build" -DCMAKE_BUILD_TYPE=Release \
      -DCMAKE_PREFIX_PATH="$root/usr" -DCMAKE_SKIP_RPATH=ON \
      -DCMAKE_C_FLAGS=-Wno-error=stringop-truncation >/dev/null
  cmake --build "$build/fork/build" -j4 >/dev/null
  install -m 0755 "$build/fork/build/rid-transmitter" "$dir/rid-transmitter"
}

case "${1:-}" in
  install)
    if ! want_remote_id; then
      remove_autostart
      echo "Direct Remote ID not enabled. Enable it later with: REMOTE_ID=yes bash modules/50-remote-id.sh install"
      exit 0
    fi
    for tool in git cmake g++ pkg-config curl; do
      command -v "$tool" >/dev/null || { echo "Missing tool: $tool" >&2; exit 1; }
    done
    build_transmitter
    sudo setcap 'cap_net_raw,cap_net_admin+eip' "$dir/rid-transmitter"
    if [ ! -f "$config" ] && [ -f "$old_config" ]; then
      mv "$old_config" "$config"
    fi
    if [ ! -f "$config" ]; then
      mkdir -p "$(dirname "$config")"
      install -m 0600 "$here/files/remote-id/config.toml" "$config"
    fi
    new="$dir/$service"
    sed -e "s|@USER@|$(id -un)|" -e "s|@DIR@|$dir|" -e "s|@CONFIG@|$config|" \
      "$here/files/remote-id/$service" > "$new"
    if ! cmp -s "$new" "$unit"; then
      sudo install -m 0644 "$new" "$unit"
      sudo systemctl daemon-reload
    fi
    rm "$new"
    ask_values
    if ! [[ "$(config_value manufacturer_code)" =~ ^[0-9A-HJ-NP-Z]{4}$ ]] ||
       ! [[ "$(config_value serial_number)" =~ ^[0-9A-HJ-NP-Z]{1,15}$ ]]; then
      echo "Invalid manufacturer_code or serial_number in $config; service not started." >&2
      exit 1
    fi
    sudo systemctl enable "$service"
    sudo systemctl restart "$service"
    echo "Remote ID started and enabled at boot ($service)."
    if [ "$(config_value serial_number)" = 123456789ABC ]; then
      echo "WARNING: the placeholder serial number is being broadcast. Edit $config."
    fi
    ;;
  uninstall)
    # The config file holds user data and is kept.
    remove_autostart
    rm -f "$dir/rid-transmitter"
    [ -d "$dir" ] && { rmdir "$dir" 2>/dev/null || echo "Kept (not empty): $dir"; }
    rm -rf "$build"
    echo "Kept: $config"
    ;;
  status)
    if [ -x "$dir/rid-transmitter" ]; then echo "Binary: $dir/rid-transmitter"; else echo "Binary: missing"; fi
    if [ -f "$config" ]; then echo "Config: $config"; else echo "Config: missing"; fi
    if [ -e /sys/class/bluetooth/hci0 ]; then echo "Bluetooth: hci0 present"; else echo "Bluetooth: no hci0"; fi
    if [ -f "$unit" ]; then
      echo "$service: $(systemctl is-enabled "$service" || true) / $(systemctl is-active "$service" || true)"
    else
      echo "$service: missing"
    fi
    ;;
  *) echo "Usage: $0 install|status|uninstall" >&2; exit 2 ;;
esac
