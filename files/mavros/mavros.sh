#!/usr/bin/env bash
# Starts MAVROS for PX4 on the M7. Connects to the TCP server of mavlink-router
# on this board. Stop with Ctrl+C. Further launch arguments are passed on.
#   mavros.sh [name:=value ...]
# No "set -u": the ROS setup scripts use unset variables.
set -e

# shellcheck disable=SC1091
. "$HOME/.config/navq95/ros2.env.sh"

exec ros2 launch mavros px4.launch fcu_url:="${FCU_URL:-tcp://127.0.0.1:5760}" "$@"
