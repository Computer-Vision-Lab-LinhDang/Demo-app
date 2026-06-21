import ctypes
import os
import subprocess
from pathlib import Path


USB_DEVICES = (
    {
        "name": "IBScan FIVE-0",
        "vendor_id": "113f",
        "product_id": "1500",
    },
    {
        "name": "Legacy USB fingerprint sensor",
        "vendor_id": "0483",
        "product_id": "5720",
    },
)

LIBRARY_NAMES = ("libIBScanUltimate.so", "libIBScanNFIQ2.so")
UDEV_RULE_PATHS = (
    Path("/etc/udev/rules.d/99-fingerprint.rules"),
    Path("/lib/udev/rules.d/99-fingerprint.rules"),
)


def probe_sensor():
    usb_rows = _read_lsusb()
    usb_diagnostics = _probe_usb_diagnostics()
    library_dirs = _candidate_library_dirs()
    libraries = _probe_libraries(library_dirs)
    devices = _match_devices(usb_rows)
    udev_rules = _probe_udev_rules()
    ready = (
        any(device["present"] for device in devices)
        and libraries["libIBScanUltimate.so"]["loadable"]
    )
    blockers = _blockers(devices, libraries, udev_rules, usb_diagnostics)
    return {
        "ready_for_capture": ready,
        "devices": devices,
        "libraries": libraries,
        "library_dirs": [str(path) for path in library_dirs],
        "udev_rules": udev_rules,
        "environment": _probe_environment(),
        "usb_diagnostics": usb_diagnostics,
        "blockers": blockers,
        "lsusb": usb_rows,
        "next_action": _next_action(devices, libraries, udev_rules, usb_diagnostics),
    }


def _read_lsusb():
    try:
        completed = subprocess.run(
            ["lsusb"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
            check=False,
        )
    except OSError as exc:
        return [{"error": "{}: {}".format(type(exc).__name__, exc)}]
    if completed.returncode != 0:
        return [{"error": completed.stderr.strip() or "lsusb failed"}]
    return [line.strip() for line in completed.stdout.splitlines() if line.strip()]


def _match_devices(usb_rows):
    devices = []
    lower_rows = [row.lower() for row in usb_rows if isinstance(row, str)]
    for device in USB_DEVICES:
        needle = "{}:{}".format(device["vendor_id"], device["product_id"]).lower()
        matches = [row for row in lower_rows if needle in row]
        devices.append(
            {
                "name": device["name"],
                "vendor_id": device["vendor_id"],
                "product_id": device["product_id"],
                "present": bool(matches),
                "matches": matches,
            }
        )
    return devices


def _candidate_library_dirs():
    env_candidates = []
    for key in ("MDGT_IBSCAN_LIB_DIR", "IBSCAN_LIB_DIR"):
        value = os.environ.get(key)
        if value:
            env_candidates.append(Path(value).expanduser())
    candidates = env_candidates + [
        Path("/usr/lib"),
        Path("/usr/local/lib"),
        Path("/usr/lib/aarch64-linux-gnu"),
        Path("/opt/IBScanUltimate/lib"),
        Path("/opt/IBScanUltimate/lib/aarch64-linux-gnu"),
    ]
    unique = []
    seen = set()
    for candidate in candidates:
        raw = str(candidate)
        if raw not in seen:
            unique.append(candidate)
            seen.add(raw)
    return unique


def _probe_libraries(library_dirs):
    result = {}
    for name in LIBRARY_NAMES:
        found_path = None
        load_error = None
        for directory in library_dirs:
            path = directory / name
            if not path.exists():
                continue
            found_path = path
            try:
                ctypes.CDLL(str(path))
                load_error = None
                break
            except OSError as exc:
                load_error = str(exc)
                break
        result[name] = {
            "present": found_path is not None,
            "path": str(found_path) if found_path else None,
            "loadable": found_path is not None and load_error is None,
            "error": load_error,
        }
    return result


def _probe_udev_rules():
    expected = [
        "{}:{}".format(device["vendor_id"], device["product_id"])
        for device in USB_DEVICES
    ]
    paths = []
    covered = set()
    for path in UDEV_RULE_PATHS:
        entry = {
            "path": str(path),
            "present": path.is_file(),
            "covered_devices": [],
            "error": None,
        }
        if path.is_file():
            try:
                text = path.read_text()
                for device in USB_DEVICES:
                    if device["vendor_id"] in text and device["product_id"] in text:
                        key = "{}:{}".format(device["vendor_id"], device["product_id"])
                        entry["covered_devices"].append(key)
                        covered.add(key)
            except Exception as exc:
                entry["error"] = "{}: {}".format(type(exc).__name__, exc)
        paths.append(entry)
    return {
        "installed": len(covered) == len(expected),
        "expected_devices": expected,
        "covered_devices": sorted(covered),
        "paths": paths,
    }


def _probe_environment():
    keys = ("MDGT_IBSCAN_LIB_DIR", "IBSCAN_LIB_DIR", "LD_LIBRARY_PATH")
    return {key: os.environ.get(key) for key in keys}


def _probe_usb_diagnostics():
    logs = _read_recent_usb_logs()
    error_keywords = (
        "error -",
        "unable to enumerate",
        "not accepting address",
        "device descriptor read",
        "device not responding",
    )
    relevant_errors = []
    for line in logs:
        if not _is_recent_dmesg_line(line):
            continue
        if any(keyword in line.lower() for keyword in error_keywords):
            relevant_errors.append(line)
    return {
        "recent_usb_logs": logs[-40:],
        "recent_usb_errors": relevant_errors[-20:],
        "has_enumeration_errors": bool(relevant_errors),
    }


def _read_recent_usb_logs():
    try:
        completed = subprocess.run(
            ["dmesg"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
            check=False,
        )
    except OSError as exc:
        return ["{}: {}".format(type(exc).__name__, exc)]
    if completed.returncode != 0:
        return [completed.stderr.strip() or "dmesg failed"]
    lines = []
    patterns = ("usb", "ibscan", "finger", "113f", "0483", "alcor", "uvc")
    for line in completed.stdout.splitlines():
        lowered = line.lower()
        if any(pattern in lowered for pattern in patterns):
            lines.append(line.strip())
    return lines[-120:]


def _is_recent_dmesg_line(line):
    uptime = _read_uptime_seconds()
    timestamp = _parse_dmesg_timestamp(line)
    if uptime is None or timestamp is None:
        return True
    window_seconds = float(os.environ.get("SENSOR_USB_ERROR_WINDOW_SECONDS", "3600"))
    return (uptime - timestamp) <= window_seconds


def _parse_dmesg_timestamp(line):
    stripped = line.lstrip()
    if not stripped.startswith("["):
        return None
    end = stripped.find("]")
    if end == -1:
        return None
    try:
        return float(stripped[1:end].strip())
    except ValueError:
        return None


def _read_uptime_seconds():
    try:
        return float(Path("/proc/uptime").read_text().split()[0])
    except Exception:
        return None


def _blockers(devices, libraries, udev_rules, usb_diagnostics):
    blockers = []
    if not any(device["present"] for device in devices):
        blockers.append("usb_device_not_present")
    if usb_diagnostics.get("has_enumeration_errors"):
        blockers.append("usb_enumeration_error")
    if not udev_rules["installed"]:
        blockers.append("udev_rules_missing")
    if not libraries["libIBScanUltimate.so"]["present"]:
        blockers.append("ibscan_runtime_missing")
    elif not libraries["libIBScanUltimate.so"]["loadable"]:
        blockers.append("ibscan_runtime_not_loadable")
    if not libraries["libIBScanNFIQ2.so"]["present"]:
        blockers.append("ibscan_nfiq2_missing")
    elif not libraries["libIBScanNFIQ2.so"]["loadable"]:
        blockers.append("ibscan_nfiq2_not_loadable")
    return blockers


def _next_action(devices, libraries, udev_rules, usb_diagnostics):
    if not any(device["present"] for device in devices):
        if usb_diagnostics.get("has_enumeration_errors"):
            return (
                "Kernel sees USB enumeration errors. Replug the sensor directly into "
                "the Jetson or a powered hub, try a different data cable/port, then rerun sensor-probe."
            )
        return "Plug in or replug the IBScan sensor, then rerun sensor-probe."
    if not udev_rules["installed"]:
        return "Install USB udev rules with drivers/ibscan/install_usb_rules_jetson.sh, replug the sensor, and rerun sensor-probe."
    if not libraries["libIBScanUltimate.so"]["present"]:
        return "Install the aarch64 IBScanUltimate SDK runtime into /opt/IBScanUltimate/lib."
    if not libraries["libIBScanUltimate.so"]["loadable"]:
        return "Fix native library dependencies for libIBScanUltimate.so and rerun ldconfig."
    return "Sensor runtime appears capture-ready. Run the IBScan capture command."
