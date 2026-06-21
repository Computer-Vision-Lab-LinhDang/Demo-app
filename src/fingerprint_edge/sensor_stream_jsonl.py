import argparse
import base64
import json
import signal
import sys
import time
from pathlib import Path

from .ibscan_capture import (
    _CaptureObserver,
    _cancel_capture_quietly,
    _get_device_info,
    _import_ibscan_driver,
    _probe_library_path,
    _public_import_result,
)
from .sensor_probe import probe_sensor


_RUNNING = True


def main(argv=None):
    parser = argparse.ArgumentParser(description="Stream IBScan preview frames as JSON lines.")
    parser.add_argument("--driver-root")
    parser.add_argument("--lib-path")
    parser.add_argument("--nfiq2-lib-path")
    parser.add_argument("--fps", type=float, default=3.0)
    parser.add_argument("--max-width", type=int, default=560)
    parser.add_argument("--max-height", type=int, default=420)
    parser.add_argument("--duration-seconds", type=float, default=0.0)
    args = parser.parse_args(argv)

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    return _run_stream(args)


def _stop(_signum, _frame):
    global _RUNNING
    _RUNNING = False


def _run_stream(args):
    global _RUNNING
    _RUNNING = True
    driver = None
    observer = None
    try:
        probe = probe_sensor()
        device_present = any(device.get("present") for device in probe.get("devices", []))
        runtime_ready = probe.get("libraries", {}).get("libIBScanUltimate.so", {}).get("loadable")
        explicit_runtime = bool(args.lib_path and Path(args.lib_path).expanduser().is_file())
        if not device_present or not (runtime_ready or explicit_runtime):
            _emit({"type": "error", "message": "IBScan runtime is not preview-ready", "probe": probe})
            return 2

        lib_path = args.lib_path or _probe_library_path(probe, "libIBScanUltimate.so")
        nfiq2_lib_path = args.nfiq2_lib_path or _probe_library_path(probe, "libIBScanNFIQ2.so")
        import_result = _import_ibscan_driver(args.driver_root)
        if not import_result["ok"]:
            _emit({"type": "error", "message": "IBScan Python driver import failed", "import": _public_import_result(import_result)})
            return 2

        driver_class = import_result["driver_class"]
        driver = driver_class(lib_path=lib_path, nfiq2_lib_path=nfiq2_lib_path)
        if not driver.open():
            _emit({"type": "error", "message": "IBScan driver failed to open a device"})
            return 2

        _emit({"type": "device", "device_info": _get_device_info(driver), "import": _public_import_result(import_result)})
        observer = _JsonlPreviewObserver(
            driver=driver,
            fps=max(0.5, float(args.fps)),
            max_width=max(64, int(args.max_width)),
            max_height=max(64, int(args.max_height)),
        )
        observer.install()
        low = getattr(driver, "driver", None)
        if low is None:
            _emit({"type": "error", "message": "Low-level IBScan driver is unavailable"})
            return 2

        low.begin_capture(2, 500, 1)
        _emit({"type": "status", "message": "streaming"})
        started = time.time()
        while _RUNNING:
            if args.duration_seconds > 0 and time.time() - started >= args.duration_seconds:
                break
            time.sleep(0.05)
        return 0
    except Exception as exc:
        _emit({"type": "error", "message": "{}: {}".format(type(exc).__name__, exc)})
        return 1
    finally:
        if driver is not None:
            low = getattr(driver, "driver", None)
            if low is not None:
                _cancel_capture_quietly(low)
        if observer is not None:
            observer.restore()
        if driver is not None:
            try:
                driver.close()
            except Exception:
                pass
        _emit({"type": "status", "message": "stopped"})


class _JsonlPreviewObserver(_CaptureObserver):
    def __init__(self, driver, fps, max_width, max_height):
        super().__init__(driver)
        self.min_interval = 1.0 / float(fps)
        self.max_width = int(max_width)
        self.max_height = int(max_height)
        self.last_emit = 0.0

    def _on_preview(self, data, width, height):
        super()._on_preview(data, width, height)
        now = time.time()
        if now - self.last_emit < self.min_interval:
            return
        preview = self.latest_preview
        if not preview:
            return
        self.last_emit = now
        display_data, display_width, display_height, scale = _downsample_grayscale(
            preview["data"],
            preview["width"],
            preview["height"],
            self.max_width,
            self.max_height,
        )
        _emit(
            {
                "type": "frame",
                "width": display_width,
                "height": display_height,
                "source_width": preview["width"],
                "source_height": preview["height"],
                "scale": scale,
                "image_base64": base64.b64encode(display_data).decode("ascii"),
                "stats": preview["stats"],
                "preview_count": self.preview_count,
            }
        )

    def _on_finger_count(self, state):
        super()._on_finger_count(state)
        _emit({"type": "finger_count", "count": int(state)})

    def _on_finger_quality(self, qualities):
        super()._on_finger_quality(qualities)
        _emit({"type": "finger_quality", "qualities": [int(item) for item in (qualities or [])]})


def _downsample_grayscale(data, width, height, max_width, max_height):
    width = int(width)
    height = int(height)
    scale = max(1, int(max((width + max_width - 1) // max_width, (height + max_height - 1) // max_height)))
    if scale <= 1:
        return bytes(data), width, height, 1
    rows = []
    for y in range(0, height, scale):
        row = data[y * width : (y + 1) * width : scale]
        rows.append(bytes(row))
    display_data = b"".join(rows)
    display_width = len(rows[0]) if rows else 0
    display_height = len(rows)
    return display_data, display_width, display_height, scale


def _emit(payload):
    sys.stdout.write(json.dumps(payload, sort_keys=True) + "\n")
    sys.stdout.flush()


if __name__ == "__main__":
    raise SystemExit(main())
