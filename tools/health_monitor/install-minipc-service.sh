#!/usr/bin/env bash
# Install (or uninstall) the boot-time Robot Health Monitor HTTPS server on mini PC.
#
# Usage on mini PC:
#   ./tools/health_monitor/install-minipc-service.sh                   # auto-detect LAN IP
#   ./tools/health_monitor/install-minipc-service.sh --ip 10.42.0.1    # pin static AP IP
#   ./tools/health_monitor/install-minipc-service.sh --uninstall
set -euo pipefail

SERVICE_NAME="dsd-health-monitor.service"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
UNIT_FILE="${UNIT_DIR}/${SERVICE_NAME}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"

IP="auto"
IFACE=""
PORT="8765"
DEMO=""
UNINSTALL=0

while [[ $# -gt 0 ]]; do
    case "$1" in
        --ip) IP="$2"; shift 2 ;;
        --iface) IFACE="$2"; shift 2 ;;
        --port) PORT="$2"; shift 2 ;;
        --demo) DEMO="--demo"; shift ;;
        --uninstall) UNINSTALL=1; shift ;;
        -h|--help)
            sed -n '2,8p' "$0"
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            exit 2
            ;;
    esac
done

if [[ $UNINSTALL -eq 1 ]]; then
    systemctl --user disable --now "${SERVICE_NAME}" 2>/dev/null || true
    rm -f "${UNIT_FILE}"
    systemctl --user daemon-reload
    echo "Removed ${SERVICE_NAME}."
    exit 0
fi

mkdir -p "${UNIT_DIR}"
EXEC_ARGS="--ip ${IP} --port ${PORT}"
[[ -n "${IFACE}" ]] && EXEC_ARGS="${EXEC_ARGS} --iface ${IFACE}"
[[ -n "${DEMO}" ]] && EXEC_ARGS="${EXEC_ARGS} ${DEMO}"

cat > "${UNIT_FILE}" <<EOF
[Unit]
Description=DSD Robot Health Monitor HTTPS Server (read-only)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=${REPO_ROOT}
ExecStart=/usr/bin/python3 ${SCRIPT_DIR}/autostart_serve.py ${EXEC_ARGS}
Restart=always
RestartSec=3
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user enable --now "${SERVICE_NAME}"

if command -v loginctl >/dev/null 2>&1; then
    if loginctl enable-linger "${USER}" 2>/dev/null; then
        echo "Enabled systemd linger for ${USER} (starts automatically on power-on without login)."
    else
        echo "Note: Could not enable linger automatically. Run once to start without login:"
        echo "  sudo loginctl enable-linger ${USER}"
    fi
fi

echo ""
echo "Installed and started: ${SERVICE_NAME}"
echo "  Status : systemctl --user status ${SERVICE_NAME}"
echo "  Logs   : journalctl --user -u ${SERVICE_NAME} -f"
echo "  CA cert: ${XDG_DATA_HOME:-$HOME/.local/share}/dsd-mobile/tls/DSD-monitor-CA.crt"
