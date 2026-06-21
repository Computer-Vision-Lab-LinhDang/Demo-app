import time
from pathlib import Path

from .ibscan_capture import (
    _CaptureObserver,
    _cancel_capture_quietly,
    _import_ibscan_driver,
    _probe_library_path,
    _public_import_result,
    save_capture_image,
)
from .sensor_probe import probe_sensor


def monitor_ibscan_preview(
    driver_root=None,
    lib_path=None,
    nfiq2_lib_path=None,
    duration=10.0,
    sample_interval=1.0,
    output_image=None,
):
    started = time.time()
    probe = probe_sensor()
    device_present = any(device.get("present") for device in probe.get("devices", []))
    runtime_ready = probe.get("libraries", {}).get("libIBScanUltimate.so", {}).get("loadable")
    explicit_runtime = bool(lib_path and Path(lib_path).expanduser().is_file())
    if not device_present or not (runtime_ready or explicit_runtime):
        return {
            "ok": False,
            "ready_for_capture": bool(device_present and (runtime_ready or explicit_runtime)),
            "elapsed_seconds": time.time() - started,
            "probe": probe,
            "error": "IBScan runtime is not preview-ready",
        }

    lib_path = lib_path or _probe_library_path(probe, "libIBScanUltimate.so")
    nfiq2_lib_path = nfiq2_lib_path or _probe_library_path(probe, "libIBScanNFIQ2.so")

    import_result = _import_ibscan_driver(driver_root)
    if not import_result["ok"]:
        return {
            "ok": False,
            "ready_for_capture": True,
            "elapsed_seconds": time.time() - started,
            "probe": probe,
            "import": import_result,
            "error": "IBScan Python driver could not be imported",
        }

    driver = None
    observer = None
    samples = []
    try:
        driver_class = import_result["driver_class"]
        driver = driver_class(lib_path=lib_path, nfiq2_lib_path=nfiq2_lib_path)
        if not driver.open():
            return {
                "ok": False,
                "ready_for_capture": True,
                "elapsed_seconds": time.time() - started,
                "probe": probe,
                "import": _public_import_result(import_result),
                "error": "IBScan driver failed to open a device",
            }

        observer = _CaptureObserver(driver)
        observer.install()
        low = getattr(driver, "driver", None)
        if low is None:
            return {
                "ok": False,
                "ready_for_capture": True,
                "elapsed_seconds": time.time() - started,
                "probe": probe,
                "import": _public_import_result(import_result),
                "error": "Low-level IBScan driver is unavailable",
            }

        low.begin_capture(2, 500, 1)
        deadline = time.time() + max(0.0, float(duration))
        next_sample = time.time()
        while time.time() < deadline:
            now = time.time()
            if now >= next_sample:
                event = observer.as_dict()
                samples.append(
                    {
                        "elapsed_seconds": now - started,
                        "finger_seen": observer.snapshot_result() is not None,
                        "latest_preview": event.get("latest_preview"),
                        "finger_count_events": event.get("finger_count_events"),
                        "finger_quality_events": event.get("finger_quality_events"),
                    }
                )
                next_sample = now + max(0.1, float(sample_interval))
            time.sleep(0.05)

        events = observer.as_dict()
        debug_preview = observer.debug_preview_snapshot()
        payload = {
            "ok": True,
            "ready_for_capture": True,
            "elapsed_seconds": time.time() - started,
            "probe": probe,
            "import": _public_import_result(import_result),
            "duration_seconds": float(duration),
            "sample_interval_seconds": float(sample_interval),
            "finger_seen": observer.snapshot_result() is not None,
            "samples": samples,
            "sensor_events": events,
        }
        if output_image and debug_preview:
            saved = save_capture_image(
                output_image,
                debug_preview["data"],
                int(debug_preview["width"]),
                int(debug_preview["height"]),
            )
            saved["mean"] = debug_preview["stats"]["mean"]
            saved["stddev"] = debug_preview["stats"]["stddev"]
            saved["source"] = "latest_preview"
            payload["preview_image"] = saved
        return payload
    except Exception as exc:
        payload = {
            "ok": False,
            "ready_for_capture": True,
            "elapsed_seconds": time.time() - started,
            "probe": probe,
            "import": _public_import_result(import_result),
            "error": "{}: {}".format(type(exc).__name__, exc),
        }
        if observer is not None:
            payload["sensor_events"] = observer.as_dict()
        return payload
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
