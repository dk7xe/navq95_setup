#!/usr/bin/env bash
# Starts MAVROS for PX4 on the M7. Connects to the UDP server of mavlink-router
# on this board (port 10000; QGroundControl uses TCP). Stop with Ctrl+C. Further launch arguments are passed on.
#   mavros.sh [name:=value ...]
# No "set -e" or "set -u": the ROS environment scripts return non-zero and use
# unset variables.

# shellcheck disable=SC1091
. "$HOME/.config/navq95/ros2.env.sh"

exec ros2 launch mavros px4.launch fcu_url:="${FCU_URL:-udp://:14540@127.0.0.1:10000}" "$@"
