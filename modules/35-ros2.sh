#!/usr/bin/env bash
# Installs ROS 2 Jazzy with rmw_zenoh, sets up the shell environment and makes
# sure a Zenoh router runs with a valid ROS_DOMAIN_ID.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
packages=(ros-jazzy-ros-base ros-jazzy-rmw-zenoh-cpp ros-dev-tools)
env_file="$HOME/.config/navq95/ros2.env.sh"
rc="$HOME/.bashrc"
begin='# >>> navq95_setup: ros2 >>>'
end='# <<< navq95_setup: ros2 <<<'
own_unit=/etc/systemd/system/ros2-zenoh-router.service
# A router installed by another project; it only gets the domain ID from us.
other_unit=zenoh-router-standalone.service
dropin=/etc/systemd/system/$other_unit.d/10-navq95-domain.conf

# Sets $domain: the trailing digits of the host name without leading zeros
# (compcom08 -> 8, ROS rejects "08" and "09"). Without a usable number the user
# is asked.
choose_domain() {
  local host num
  host="$(hostname -s)"
  num="${host##*[!0-9]}"
  if [ -n "$num" ] && [ "${#num}" -le 6 ] && [ "$((10#$num))" -le 232 ]; then
    domain=$((10#$num))
    return 0
  fi

  echo "Host name '$host' does not end in a usable domain ID."
  while true; do
    printf 'ROS_DOMAIN_ID (0-232): ' >&2
    if ! read -r num; then
      echo "No input. Run the installer in a terminal to enter the domain ID." >&2
      exit 1
    fi
    if [[ "$num" =~ ^[0-9]{1,3}$ ]] && [ "$((10#$num))" -le 232 ]; then
      domain=$((10#$num))
      return 0
    fi
    echo "Please enter a whole number from 0 to 232." >&2
  done
}

installed() { dpkg-query -W -f='${db:Status-Status}' "$1" 2>/dev/null | grep -qx installed; }

install_packages() {
  local missing=() p
  for p in "${packages[@]}"; do installed "$p" || missing+=("$p"); done
  if [ ${#missing[@]} -eq 0 ]; then
    echo "Packages already installed."
    return 0
  fi

  # The steps follow docs.ros.org/en/jazzy, "Ubuntu (deb packages)".
  # Set locale: only needed if the current one is not UTF-8.
  if ! locale charmap | grep -qx 'UTF-8'; then
    sudo apt-get update
    sudo apt-get install -y locales
    sudo locale-gen en_US en_US.UTF-8
    sudo update-locale LC_ALL=en_US.UTF-8 LANG=en_US.UTF-8
    export LANG=en_US.UTF-8 LC_ALL=en_US.UTF-8
  fi

  # Enable required repositories.
  if ! installed ros2-apt-source; then
    sudo apt-get update
    sudo apt-get install -y software-properties-common curl
    sudo add-apt-repository -y universe
    local version codename deb
    version="$(curl -fsSL -o /dev/null -w '%{url_effective}' \
      https://github.com/ros-infrastructure/ros-apt-source/releases/latest | awk -F/ '{print $NF}')"
    codename="$(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}")"
    deb="$(mktemp --suffix=.deb)"
    curl -fsSL -o "$deb" "https://github.com/ros-infrastructure/ros-apt-source/releases/download/$version/ros2-apt-source_$version.${codename}_all.deb"
    sudo dpkg -i "$deb"
    rm -f "$deb"
  fi
  # ros-dev-tools needs these suites on Ubuntu 24.04.
  grep -qs 'noble-updates' /etc/apt/sources.list.d/ubuntu.sources \
    || echo "Warning: noble-updates is not listed in ubuntu.sources; ros-dev-tools may fail."

  sudo apt-get update
  # The guide recommends upgrading first. apt lists the packages and asks, since
  # an upgrade can also replace parts of the board image.
  sudo apt-get upgrade || echo "Upgrade skipped."
  sudo apt-get install -y "${missing[@]}"
}

write_env() {
  mkdir -p "$(dirname "$env_file")"
  if [ ! -e "$env_file" ]; then
    cat > "$env_file" <<EOF
# ROS 2 environment (navq95_setup). Your changes here are kept.
source /opt/ros/jazzy/setup.bash
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=$domain
[ -f "\$HOME/ros2_ws/install/setup.bash" ] && source "\$HOME/ros2_ws/install/setup.bash"
EOF
  fi
  if ! grep -qF "$begin" "$rc"; then
    printf '%s\n[ -f "%s" ] && source "%s"\n%s\n' "$begin" "$env_file" "$env_file" "$end" >> "$rc"
  fi
  echo "Environment: $env_file (loaded by $rc)"
}

domain_id() { sed -n 's/^export ROS_DOMAIN_ID=//p' "$env_file"; }

# Writes stdin to $1 as root if the content differs; returns 1 if unchanged.
root_file() {
  local tmp
  tmp="$(mktemp)"
  cat > "$tmp"
  if cmp -s "$tmp" "$1"; then rm -f "$tmp"; return 1; fi
  sudo mkdir -p "$(dirname "$1")"
  sudo install -m 0644 "$tmp" "$1"
  rm -f "$tmp"
}

setup_router() {
  local unit
  if systemctl cat "$other_unit" >/dev/null 2>&1; then
    unit=$other_unit
    if printf '[Service]\nEnvironment=ROS_DOMAIN_ID=%s\n' "$(domain_id)" | root_file "$dropin"; then
      sudo systemctl daemon-reload
      sudo systemctl restart "$unit"
    fi
  else
    unit=ros2-zenoh-router.service
    if sed -e "s|@USER@|$(id -un)|" -e "s|@ENV_FILE@|$env_file|" "$here/files/ros2/ros2-zenoh-router.service" \
        | root_file "$own_unit"; then
      sudo systemctl daemon-reload
      sudo systemctl restart "$unit"
    fi
  fi
  systemctl is-enabled -q "$unit" || sudo systemctl enable --now "$unit"
  echo "Zenoh router: $unit, ROS_DOMAIN_ID=$(domain_id)"
}

case "${1:-}" in
  install)
    # Ask before the long part starts. An existing environment file keeps its ID.
    [ -e "$env_file" ] || choose_domain
    install_packages
    write_env
    setup_router
    ;;
  uninstall)
    # ROS packages stay installed; only the configuration added here is removed.
    sed -i "/^$begin\$/,/^$end\$/d" "$rc"
    if [ -e "$dropin" ]; then
      sudo rm "$dropin"
      sudo systemctl daemon-reload
      sudo systemctl restart "$other_unit"
    fi
    if [ -e "$own_unit" ]; then
      sudo systemctl disable --now ros2-zenoh-router.service
      sudo rm "$own_unit"
      sudo systemctl daemon-reload
    fi
    echo "Configuration removed (ROS packages and $env_file are kept)."
    ;;
  status)
    for p in "${packages[@]}"; do
      if installed "$p"; then echo "Installed: $p"; else echo "Missing: $p"; fi
    done
    if [ -f "$env_file" ]; then echo "ROS_DOMAIN_ID=$(domain_id)"; else echo "Environment: not set up"; fi
    for u in "$other_unit" ros2-zenoh-router.service; do
      if systemctl cat "$u" >/dev/null 2>&1; then
        echo "$u: $(systemctl is-enabled "$u") / $(systemctl is-active "$u")"
      fi
    done
    ;;
  *) echo "Usage: $0 install|status|uninstall" >&2; exit 2 ;;
esac
