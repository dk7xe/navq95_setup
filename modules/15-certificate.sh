#!/usr/bin/env bash
# Self-signed TLS certificate of the board in ~/.config/navq95/tls, used by the
# web interface and by MediaMTX. An existing certificate is kept; delete the
# folder and run this step again for a new one.
set -euo pipefail

dir="${TLS_DIR:-$HOME/.config/navq95/tls}"
cert="$dir/cert.pem"
key="$dir/key.pem"

fingerprint() { openssl x509 -in "$cert" -noout -fingerprint -sha256 | cut -d= -f2; }

make_certificate() {
  local host san ip
  host="$(hostname -s)"
  san="DNS:$host,DNS:$host.local,DNS:localhost,IP:127.0.0.1"
  # The addresses of today, for access without name resolution.
  for ip in $(hostname -I); do
    case "$ip" in fe80:*) ;; *) san="$san,IP:$ip" ;; esac
  done
  mkdir -p "$dir"
  chmod 0700 "$dir"
  (umask 077 && openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes \
    -days 825 -subj "/CN=$host" -addext "subjectAltName=$san" \
    -addext "basicConstraints=critical,CA:FALSE" -addext "extendedKeyUsage=serverAuth" \
    -keyout "$key" -out "$cert" 2>/dev/null)
}

case "${1:-}" in
  install)
    command -v openssl >/dev/null || { echo "Missing tool: openssl" >&2; exit 1; }
    if [ -s "$cert" ] && [ -s "$key" ]; then
      echo "Certificate kept: $cert"
    else
      make_certificate
      echo "Certificate created: $cert"
      # A new certificate for services that already use the old one.
      if systemctl is-active -q web-bootup.service; then sudo systemctl restart web-bootup.service; fi
      if grep -qF "$cert" /usr/local/etc/mediamtx.yml 2>/dev/null; then
        sudo systemctl restart mediamtx.service
      fi
    fi
    echo "Certificate SHA-256: $(fingerprint)"
    ;;
  uninstall)
    rm -f "$cert" "$key"
    [ -d "$dir" ] && { rmdir "$dir" 2>/dev/null || echo "Kept (not empty): $dir"; }
    echo "Certificate removed."
    ;;
  status)
    if [ -s "$cert" ] && [ -s "$key" ]; then
      echo "Certificate: $cert"
      echo "SHA-256: $(fingerprint)"
      openssl x509 -in "$cert" -noout -enddate | sed 's/^notAfter=/Valid until: /'
    else
      echo "Certificate: missing"
    fi
    ;;
  *) echo "Usage: $0 install|status|uninstall" >&2; exit 2 ;;
esac
