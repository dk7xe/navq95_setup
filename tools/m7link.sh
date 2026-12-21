#!/usr/bin/env bash
# M7 <-> A55 Ethernet without a T1 device. Lasts until "down" or a reboot.
#   sudo bash m7link.sh up|down
set -eu
[ "$(id -u)" -eq 0 ] || { echo "Run with sudo"; exit 1; }

M7_MAC=02:04:9f:00:11:00
LINUX_MAC=02:04:9f:00:11:01   # fixed, so the M7's ARP table stays valid

down() {
  tc qdisc del dev end1 clsact 2>/dev/null || true
  ip link del m7br0 2>/dev/null || true
}

up() {
  if ip addr show | grep -q 'inet 10\.0\.0\.10/'; then echo "10.0.0.10 is already in use"; exit 1; fi
  if tc qdisc show dev end1 | grep -q clsact; then echo "end1 already has tc rules"; exit 1; fi
  trap down ERR
  ip link add m7br0 address "$LINUX_MAC" type veth peer name m7br1
  for dev in m7br0 m7br1; do
    nmcli device set "$dev" managed no >/dev/null 2>&1 || true
    sysctl -q -w "net.ipv6.conf.$dev.disable_ipv6=1"
    ip link set "$dev" up
  done
  ip link add link m7br0 name m7br0.20 type vlan id 20
  ip link set m7br0.20 up
  ip addr add 10.0.0.10/24 dev m7br0.20
  tc qdisc add dev end1 clsact
  tc filter add dev end1 ingress protocol all prio 1 flower src_mac "$M7_MAC" \
    action mirred egress redirect dev m7br1
  tc qdisc add dev m7br1 clsact
  tc filter add dev m7br1 ingress protocol all prio 1 flower \
    action mirred egress redirect dev end1
  trap - ERR
  sleep 1
  ping -c 3 -W 1 10.0.0.2 | tail -3 || true
}

case "${1:-}" in
  up) up ;;
  down) down; echo "removed" ;;
  *) echo "Usage: $0 up|down"; exit 2 ;;
esac
