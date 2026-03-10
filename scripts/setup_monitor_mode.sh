#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_PYTHON="${ROOT_DIR}/.venv/bin/python"
IFACE="${1:-}"
AUTO_MONITOR="true"
ALLOW_DEFAULT_ROUTE="false"
FORCE_MONITOR="${AIRSTACK_FORCE:-}"
BASE_IFACE=""

if [[ -x "${VENV_PYTHON}" ]]; then
  CFG_OUT="$("${VENV_PYTHON}" - <<'PY'
from pathlib import Path
import yaml

cfg_path = Path("/etc/airstack/config.yaml")
cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
wireless = cfg.get("wireless", {}) if isinstance(cfg, dict) else {}
auto_monitor = str(wireless.get("auto_monitor", "true")).lower()
allow_default = str(wireless.get("allow_monitor_on_default_route", "false")).lower()
iface = (
    str(wireless.get("interface", "")).strip()
    or str(cfg.get("modes", {}).get("dronewatch", {}).get("capture_interface", "")).strip()
    or str(cfg.get("modes", {}).get("remote_id_spoofer", {}).get("interface", "")).strip()
    or "wlan1"
)
print(auto_monitor, allow_default, iface)
PY
)"
  read -r AUTO_MONITOR ALLOW_DEFAULT_ROUTE IFACE_FROM_CFG <<< "${CFG_OUT}"
fi

if [[ -z "${IFACE}" && -n "${IFACE_FROM_CFG:-}" ]]; then
  IFACE="${IFACE_FROM_CFG}"
fi

if [[ -n "${IFACE}" && "${IFACE}" == *mon && ${#IFACE} -gt 3 ]]; then
  BASE_IFACE="${IFACE%mon}"
else
  BASE_IFACE="${IFACE}"
fi

if [[ -z "${FORCE_MONITOR}" ]]; then
  if [[ "${AUTO_MONITOR}" == "false" || "${AUTO_MONITOR}" == "0" ]]; then
    echo "Auto monitor mode disabled in config; skipping."
    exit 0
  fi

  if [[ -n "${BASE_IFACE}" ]] && ip route show default | grep -q "dev ${BASE_IFACE}"; then
    if [[ "${ALLOW_DEFAULT_ROUTE}" != "true" && "${ALLOW_DEFAULT_ROUTE}" != "1" ]]; then
      echo "Skipping monitor mode for ${BASE_IFACE} (default route active)."
      exit 0
    fi
  fi
fi

if [[ -z "${IFACE}" ]]; then
  IFACE="wlan1"
fi
if [[ -z "${BASE_IFACE}" ]]; then
  BASE_IFACE="${IFACE}"
fi

if [[ "${EUID}" -ne 0 ]]; then
  echo "Run as root: sudo ./scripts/setup_monitor_mode.sh [iface]"
  exit 1
fi

if ! /sbin/ip link show "${BASE_IFACE}" >/dev/null 2>&1; then
  echo "Interface ${BASE_IFACE} not found; skipping monitor mode setup."
  exit 0
fi


if [[ ! -x "/usr/sbin/iw" ]]; then
  echo "iw is not installed"
  exit 1
fi

ensure_monitor_capable_driver() {
  local nexmon_ko="/home/pi/nexmon/patches/driver/brcmfmac_5.10.y-nexmon/brcmfmac.ko"
  if [[ ! -f "${nexmon_ko}" ]]; then
    return 0
  fi

  if /sbin/lsmod | /bin/grep -q '^brcmfmac '; then
    /sbin/modprobe -r brcmfmac brcmutil cfg80211 || true
  fi
  /sbin/modprobe cfg80211 || true
  /sbin/modprobe brcmutil || true
  if ! /sbin/insmod "${nexmon_ko}" >/dev/null 2>&1; then
    /sbin/modprobe brcmfmac || true
  fi
  /bin/sleep 1
}

reload_brcmfmac_stack() {
  /sbin/modprobe -r brcmfmac brcmutil cfg80211 || true
  /bin/sleep 1
  /sbin/modprobe cfg80211 || true
  /sbin/modprobe brcmutil || true
  /sbin/modprobe brcmfmac || true
  /bin/sleep 1
}

ensure_monitor_capable_driver

MON_IFACE="${BASE_IFACE}mon"

if /sbin/ip link show "${MON_IFACE}" >/dev/null 2>&1; then
  echo "Monitor interface ${MON_IFACE} already exists."
  /usr/sbin/iw dev "${MON_IFACE}" info || true
  exit 0
fi

echo "Creating monitor interface for ${IFACE}"
if /usr/sbin/iw dev "${BASE_IFACE}" interface add "${MON_IFACE}" type monitor; then
  /sbin/ip link set "${MON_IFACE}" up || true
  echo "Created ${MON_IFACE}"
  /usr/sbin/iw dev "${MON_IFACE}" info || true
  exit 0
fi

echo "Monitor add failed; reloading brcmfmac and retrying"
reload_brcmfmac_stack
if /usr/sbin/iw dev "${BASE_IFACE}" interface add "${MON_IFACE}" type monitor; then
  /sbin/ip link set "${MON_IFACE}" up || true
  echo "Created ${MON_IFACE} after driver reload"
  /usr/sbin/iw dev "${MON_IFACE}" info || true
  exit 0
fi

if [[ -x "/usr/bin/monstart" ]]; then
  echo "Falling back to native monstart"
  /usr/bin/monstart >/dev/null 2>&1 || true
  if /usr/sbin/iw dev "${MON_IFACE}" info >/dev/null 2>&1; then
    /sbin/ip link set "${MON_IFACE}" up || true
    echo "Created ${MON_IFACE} via monstart"
    /usr/sbin/iw dev "${MON_IFACE}" info || true
    exit 0
  fi
fi

echo "Falling back to switch ${BASE_IFACE} to monitor mode"
/sbin/ip link set "${BASE_IFACE}" down
/usr/sbin/iw dev "${BASE_IFACE}" set type monitor
/sbin/ip link set "${BASE_IFACE}" up

echo "Done. Interface status:"
/usr/sbin/iw dev "${BASE_IFACE}" info

