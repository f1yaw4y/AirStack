#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKSPACE_DIR="$(cd "${ROOT_DIR}/.." && pwd)"
VENV_DIR="${ROOT_DIR}/.venv"
CONFIG_DIR="/etc/airstack"
DATA_DIR="/var/lib/airstack"
INSTALL_IFACE="${1:-wlan1}"
SERVICE_PATH="/etc/systemd/system/airstack.service"
PWN_SRC_DIR="${WORKSPACE_DIR}/pwnagotchi-noai"
PWN_ALT_SRC_DIR="${ROOT_DIR}/alt-software/pwnagotchi-noai"
PWN_TARGET_DIR="/opt/pwnagotchi-noai"
PWN_ETC_DIR="/etc/pwnagotchi"
BETTERCAP_CAPLET="/etc/airstack/bettercap-pwnagotchi.cap"
BETTERCAP_SERVICE_PATH="/etc/systemd/system/bettercap.service"
SPLASH_SERVICE_PATH="/etc/systemd/system/airstack-splash.service"
MONSTART_BIN="/usr/local/bin/airstack-monstart"
MONSTOP_BIN="/usr/local/bin/airstack-monstop"
PWN_DROPIN_FILE="${PWN_ETC_DIR}/conf.d/airstack.toml"
SPLASH_IMAGE_SRC="${ROOT_DIR}/assets/boot-logo.png"
SPLASH_IMAGE_DEST="${CONFIG_DIR}/boot-splash.png"

if [[ "${EUID}" -ne 0 ]]; then
  echo "Please run as root: sudo ./install.sh"
  exit 1
fi

fail() {
  echo "ERROR: $1" >&2
  exit 1
}

echo "[1/12] Installing apt packages"
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y \
  python3 python3-venv python3-pip python3-dev \
  i2c-tools bluez tshark iw \
  nmap \
  libdbus-1-dev libdbus-glib-1-dev pkg-config \
  swig \
  fonts-dejavu-core

# Optional packages vary by distro release (e.g. Buster has no bettercap/liblgpio apt packages).
DEBIAN_FRONTEND=noninteractive apt-get install -y bettercap || true
DEBIAN_FRONTEND=noninteractive apt-get install -y liblgpio-dev liblgpio1 || true

echo "[2/12] Enabling I2C interface (non-fatal if unavailable)"
if command -v raspi-config >/dev/null 2>&1; then
  raspi-config nonint do_i2c 0 || true
fi

echo "[3/12] Creating virtual environment"
python3 -m venv "${VENV_DIR}"
"${VENV_DIR}/bin/pip" install --upgrade pip wheel
"${VENV_DIR}/bin/pip" install -r "${ROOT_DIR}/requirements.txt"
if [[ -f "${PWN_SRC_DIR}/pyproject.toml" || -f "${PWN_ALT_SRC_DIR}/pyproject.toml" ]]; then
  if [[ -f "${PWN_SRC_DIR}/pyproject.toml" ]]; then
    PWN_ACTIVE_SRC="${PWN_SRC_DIR}"
  else
    PWN_ACTIVE_SRC="${PWN_ALT_SRC_DIR}"
  fi
  echo "Installing local pwnagotchi source from ${PWN_ACTIVE_SRC}"
  rm -rf "${PWN_TARGET_DIR}"
  cp -a "${PWN_ACTIVE_SRC}" "${PWN_TARGET_DIR}"
  "${VENV_DIR}/bin/pip" install "${PWN_ACTIVE_SRC}"
else
  echo "pwnagotchi source not found at ${PWN_SRC_DIR} or ${PWN_ALT_SRC_DIR}; Pwnagotchi mode may fail until source is added."
fi

echo "[4/12] Creating config/data directories"
mkdir -p "${CONFIG_DIR}" "${DATA_DIR}"
mkdir -p "${CONFIG_DIR}/plugins"
if [[ ! -f "${CONFIG_DIR}/config.yaml" ]]; then
  cp "${ROOT_DIR}/config/default.yaml" "${CONFIG_DIR}/config.yaml"
fi
if [[ -f "${SPLASH_IMAGE_SRC}" ]]; then
  cp "${SPLASH_IMAGE_SRC}" "${SPLASH_IMAGE_DEST}"
else
  echo "Splash source image missing at ${SPLASH_IMAGE_SRC}; continuing without copied splash asset."
fi

echo "[5/12] Writing monitor helper scripts"
cat > "${MONSTART_BIN}" <<EOF
#!/usr/bin/env bash
set -euo pipefail
export AIRSTACK_FORCE=1
exec /bin/bash "${ROOT_DIR}/scripts/setup_monitor_mode.sh" "\${1:-}"
EOF
chmod +x "${MONSTART_BIN}"

cat > "${MONSTOP_BIN}" <<EOF
#!/usr/bin/env bash
set -euo pipefail
IFACE=""
if [[ -n "\${1:-}" ]]; then
  IFACE="\${1}"
fi
if [[ -z "\${IFACE}" && -x "${VENV_DIR}/bin/python" ]]; then
  IFACE="$("${VENV_DIR}/bin/python" - <<'PY'
from pathlib import Path
import yaml

cfg_path = Path("/etc/airstack/config.yaml")
iface = "wlan1"
if cfg_path.exists():
    cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    iface = (
        str(cfg.get("wireless", {}).get("interface", "")).strip()
        or str(cfg.get("modes", {}).get("dronewatch", {}).get("capture_interface", "")).strip()
        or str(cfg.get("modes", {}).get("remote_id_spoofer", {}).get("interface", "")).strip()
        or "wlan1"
    )
print(iface)
PY
)"
fi
IFACE="\${IFACE:-wlan1}"
MON_IFACE="\${IFACE}mon"
if /sbin/ip link show "\${MON_IFACE}" >/dev/null 2>&1; then
  /sbin/ip link set "\${MON_IFACE}" down || true
  /usr/sbin/iw dev "\${MON_IFACE}" del || true
fi
/sbin/ip link set "\${IFACE}" down || true
/usr/sbin/iw dev "\${IFACE}" set type managed || true
/sbin/ip link set "\${IFACE}" up || true
EOF
chmod +x "${MONSTOP_BIN}"

echo "[6/12] Preparing pwnagotchi runtime config"
mkdir -p "${PWN_ETC_DIR}/conf.d" "${PWN_ETC_DIR}/custom-plugins" "${PWN_ETC_DIR}/handshakes" "${PWN_ETC_DIR}/log"
cat > /etc/tmpfiles.d/pwnagotchi.conf <<EOF
d /run/pwnagotchi/disk/pwnagotchi 0755 root root -
EOF
systemd-tmpfiles --create /etc/tmpfiles.d/pwnagotchi.conf || true
if [[ -f "${PWN_TARGET_DIR}/pwnagotchi/defaults.toml" && ! -f "${PWN_ETC_DIR}/default.toml" ]]; then
  cp "${PWN_TARGET_DIR}/pwnagotchi/defaults.toml" "${PWN_ETC_DIR}/default.toml"
fi
cat > "${PWN_DROPIN_FILE}" <<EOF
[main]
iface = "${INSTALL_IFACE}"
mon_start_cmd = "${MONSTART_BIN}"
mon_stop_cmd = "${MONSTOP_BIN}"
no_restart = true

[main.plugins.fix_services]
enabled = false

[main.plugins.auto-update]
enabled = false

[ui.display]
enabled = true
rotation = 0
type = "oledhat"

[bettercap]
hostname = "127.0.0.1"
scheme = "http"
port = 8081
username = "pwnagotchi"
password = "pwnagotchi"
EOF

echo "[7/12] Configuring bettercap API service"
cat > "${BETTERCAP_CAPLET}" <<EOF
set api.rest.address 127.0.0.1
set api.rest.port 8081
set api.rest.username pwnagotchi
set api.rest.password pwnagotchi
api.rest on
events.stream on
EOF

echo "Configuring boot splash service"
cat > "${SPLASH_SERVICE_PATH}" <<EOF
[Unit]
Description=AirStack OLED boot splash
DefaultDependencies=no
After=local-fs.target systemd-modules-load.service
Before=basic.target airstack.service

[Service]
Type=simple
ExecStart=${VENV_DIR}/bin/python ${ROOT_DIR}/scripts/show_oled_splash.py --config ${CONFIG_DIR}/config.yaml --image ${SPLASH_IMAGE_DEST} --hold-s 0.5 --hold-until-service airstack.service
TimeoutStartSec=8

[Install]
WantedBy=sysinit.target
EOF

cat > "${BETTERCAP_SERVICE_PATH}" <<EOF
[Unit]
Description=Bettercap API service for Pwnagotchi
After=network.target

[Service]
Type=simple
ExecStart=/usr/bin/bettercap -caplet ${BETTERCAP_CAPLET}
Restart=always
RestartSec=2

[Install]
WantedBy=multi-user.target
EOF

echo "[8/12] Persisting capture interface and mode config (${INSTALL_IFACE})"
"${VENV_DIR}/bin/python" - <<PY
from pathlib import Path
import yaml

path = Path("${CONFIG_DIR}/config.yaml")
cfg = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
cfg.setdefault("wireless", {})
cfg["wireless"]["interface"] = "${INSTALL_IFACE}"
cfg.setdefault("modes", {})
cfg["modes"].setdefault("dronewatch", {})
cfg["modes"]["dronewatch"]["capture_interface"] = "${INSTALL_IFACE}"
cfg["modes"].setdefault("remote_id_spoofer", {})
cfg["modes"]["remote_id_spoofer"]["interface"] = "${INSTALL_IFACE}"
cfg["modes"].setdefault("pwnagotchi", {})
cfg["modes"]["pwnagotchi"].setdefault("launch_command", "pwnagotchi --config /etc/pwnagotchi/default.toml --user-config /etc/pwnagotchi/config.toml")
cfg["modes"]["pwnagotchi"]["workdir"] = "${PWN_TARGET_DIR}"
path.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
print("Updated", path)
PY

echo "[9/12] Installing systemd service (auto monitor-mode)"
cat > "${SERVICE_PATH}" <<EOF
[Unit]
Description=AirStack Pi Firmware Stack
After=network.target bluetooth.target

[Service]
Type=simple
WorkingDirectory=${ROOT_DIR}
ExecStartPre=-/bin/bash ${ROOT_DIR}/scripts/setup_monitor_mode.sh
ExecStart=${VENV_DIR}/bin/python -m airstack --defaults ${ROOT_DIR}/config/default.yaml --config ${CONFIG_DIR}/config.yaml
Restart=always
RestartSec=2
User=root

[Install]
WantedBy=multi-user.target
EOF

echo "[10/12] Preparing services and monitor mode"
systemctl daemon-reload
systemctl disable --now bettercap.service || true
systemctl enable airstack-splash.service
systemctl restart airstack-splash.service || true
/bin/bash "${ROOT_DIR}/scripts/setup_monitor_mode.sh" || true

echo "[11/12] Enabling and starting AirStack"
systemctl enable airstack.service
systemctl restart airstack.service

echo "[12/12] Running install-time validations"
systemctl is-active --quiet airstack.service || fail "airstack.service is not active"

ACTIVE_IFACE="$("${VENV_DIR}/bin/python" - <<PY
from pathlib import Path
import yaml

cfg_path = Path("${CONFIG_DIR}/config.yaml")
cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
iface = (
    str(cfg.get("wireless", {}).get("interface", "")).strip()
    or str(cfg.get("modes", {}).get("dronewatch", {}).get("capture_interface", "")).strip()
    or str(cfg.get("modes", {}).get("remote_id_spoofer", {}).get("interface", "")).strip()
    or "${INSTALL_IFACE}"
)
print(iface)
PY
)"
if ! ip link show "${ACTIVE_IFACE}" >/dev/null 2>&1; then
  echo "Skipping monitor check; interface ${ACTIVE_IFACE} not found."
elif ip route show default | grep -q "dev ${ACTIVE_IFACE}"; then
  echo "Skipping monitor check on ${ACTIVE_IFACE} (default route active)."
elif ! iw dev "${ACTIVE_IFACE}" info | grep -q "type monitor"; then
  fail "Interface ${ACTIVE_IFACE} is not in monitor mode"
fi

echo "Install complete."
echo "Wireless interface seeded to: ${INSTALL_IFACE}"
echo "Service status: systemctl status airstack.service --no-pager"
echo "Note: bettercap.service is intentionally disabled by default and is started/stopped by Pwnagotchi mode."

