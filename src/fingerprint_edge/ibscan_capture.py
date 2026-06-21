import importlib
import importlib.util
import os
import sys
import time
import __future__
import ctypes
from pathlib import Path

from .edge_store import EdgeStore
from .sensor_probe import probe_sensor


DEFAULT_DRIVER_ROOTS = (
    "/home/binhan1/SDK-Fingerprint-sensor/jetson-nano-fingerpint",
    "/home/binhan1/jetson-fingerverify-app",
    "/home/linhdang/workspace2/jetson-fingerverify-app",
)


def capture_ibscan(
    driver_root=None,
    lib_path=None,
    nfiq2_lib_path=None,
    mode="verify",
    capture_duration=4.0,
    wait_for_finger_timeout=0.0,
    output_image=None,
    output_dir=None,
    debug_preview_image=None,
    state_dir=None,
    subject_id=None,
    finger_id=None,
    sample_id=None,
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
            "error": "IBScan runtime is not capture-ready",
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

        device_info = _get_device_info(driver)
        outcome = _capture_from_driver(driver, mode, capture_duration, wait_for_finger_timeout)
        result = outcome.result
        payload = _capture_result_payload(result)
        payload.update(
            {
                "ok": bool(payload.get("success")),
                "ready_for_capture": True,
                "elapsed_seconds": time.time() - started,
                "probe": probe,
                "import": _public_import_result(import_result),
                "device_info": device_info,
                "mode": mode,
                "capture_source": outcome.source,
                "sensor_events": outcome.events,
            }
        )
        if outcome.fallback_reason:
            payload["fallback_reason"] = outcome.fallback_reason
        if debug_preview_image and outcome.debug_preview:
            debug = outcome.debug_preview
            preview_save = save_capture_image(
                debug_preview_image,
                debug["data"],
                int(debug["width"]),
                int(debug["height"]),
            )
            preview_save["mean"] = debug["stats"]["mean"]
            preview_save["stddev"] = debug["stats"]["stddev"]
            preview_save["source"] = "latest_preview"
            payload["debug_preview_image"] = preview_save
        if not payload["ok"]:
            return payload

        output_path = _resolve_output_path(output_image, output_dir, subject_id, finger_id)
        save_result = save_capture_image(
            output_path,
            result.image_data,
            int(result.width),
            int(result.height),
        )
        payload["saved_image"] = save_result

        if state_dir and subject_id and finger_id:
            store = EdgeStore(state_dir)
            enrollment = store.register_sample(
                image_path=save_result["path"],
                subject_id=subject_id,
                finger_id=finger_id,
                sample_id=sample_id,
                capture_mode="ibscan_{}".format(mode),
                metadata={
                    "sensor": "IBScan",
                    "device_info": device_info,
                    "quality_score": payload.get("quality_score"),
                    "nfiq2_score": payload.get("nfiq2_score"),
                    "is_spoof": payload.get("is_spoof"),
                },
            )
            payload["registered_enrollment"] = enrollment.as_dict()
        return payload
    except Exception as exc:
        return {
            "ok": False,
            "ready_for_capture": True,
            "elapsed_seconds": time.time() - started,
            "probe": probe,
            "import": _public_import_result(import_result),
            "error": "{}: {}".format(type(exc).__name__, exc),
        }
    finally:
        if driver is not None:
            try:
                driver.close()
            except Exception:
                pass


def save_capture_image(path, image_data, width, height):
    path = Path(path).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    suffix = path.suffix.lower()
    if suffix == ".png":
        try:
            from PIL import Image

            image = Image.frombytes("L", (width, height), image_data)
            image.save(str(path))
            return {
                "path": str(path),
                "format": "png",
                "bytes": path.stat().st_size,
                "width": width,
                "height": height,
            }
        except Exception as exc:
            raise RuntimeError("Failed to save PNG; use .pgm or install Pillow: {}".format(exc))

    with path.open("wb") as handle:
        handle.write("P5\n{} {}\n255\n".format(width, height).encode("ascii"))
        handle.write(image_data)
    return {
        "path": str(path),
        "format": "pgm",
        "bytes": path.stat().st_size,
        "width": width,
        "height": height,
    }


def _import_ibscan_driver(driver_root):
    candidates = []
    env_root = os.environ.get("IBSCAN_DRIVER_ROOT")
    if driver_root:
        candidates.append(driver_root)
    if env_root:
        candidates.append(env_root)
    candidates.extend(DEFAULT_DRIVER_ROOTS)

    attempted = []
    for candidate in candidates:
        path = Path(candidate).expanduser()
        if not path.exists():
            attempted.append({"path": str(path), "exists": False})
            continue
        raw = str(path.resolve())
        if raw not in sys.path:
            sys.path.insert(0, raw)
        attempted.append({"path": raw, "exists": True})
        compat_result = _preload_ibscan_types_python38_compat(path)
        if compat_result:
            attempted[-1]["python38_compat"] = compat_result
        try:
            module = importlib.import_module("mdgt_edge.sensor.ibscan_driver")
            driver_compat = _patch_ibscan_driver_module(module)
            return {
                "ok": True,
                "driver_root": raw,
                "attempted": attempted,
                "driver_compat": driver_compat,
                "driver_class": module.IBScanSensorDriver,
            }
        except Exception as exc:
            attempted[-1]["error"] = "{}: {}".format(type(exc).__name__, exc)
            _clear_ibscan_imports()

    return {
        "ok": False,
        "attempted": attempted,
        "error": "Could not import mdgt_edge.sensor.ibscan_driver",
    }


def _probe_library_path(probe, name):
    path = probe.get("libraries", {}).get(name, {}).get("path")
    if path and Path(path).expanduser().is_file():
        return path
    return None


def _preload_ibscan_types_python38_compat(driver_root):
    source_path = driver_root / "mdgt_edge" / "sensor" / "ibscan_types.py"
    if not source_path.is_file():
        return {"applied": False, "reason": "ibscan_types_missing"}

    module_name = "mdgt_edge.sensor.ibscan_types"
    try:
        source = source_path.read_text(encoding="utf-8")
        source, abi_patch = _patch_ibscan_types_source(source)
        spec = importlib.util.spec_from_file_location(module_name, str(source_path))
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        flags = __future__.annotations.compiler_flag if hasattr(__future__, "annotations") else 0
        code = compile(
            source,
            str(source_path),
            "exec",
            flags=flags,
            dont_inherit=True,
        )
        exec(code, module.__dict__)
        return {
            "applied": True,
            "module": module_name,
            "path": str(source_path),
            "abi_patch": abi_patch,
        }
    except Exception as exc:
        sys.modules.pop(module_name, None)
        return {"applied": False, "error": "{}: {}".format(type(exc).__name__, exc)}


def _patch_ibscan_types_source(source):
    """Patch known third-party ctypes drift against IBScanUltimate Linux headers."""
    replacements = {
        "DWORD is mapped to c_ulong": "DWORD is mapped to c_uint",
        '("Width", c_ulong)': '("Width", c_uint)',
        '("Height", c_ulong)': '("Height", c_uint)',
        '("ProcessThres", c_ulong)': '("ProcessThres", c_uint)',
    }
    applied = []
    patched = source
    for before, after in replacements.items():
        if before in patched:
            patched = patched.replace(before, after)
            applied.append(before)
    return patched, {
        "applied": bool(applied),
        "reason": "IBScanUltimate Linux DWORD is unsigned int, not unsigned long",
        "replacements": applied,
    }


def _patch_ibscan_driver_module(module):
    driver_class = getattr(module, "IBScanUltimateDriver", None)
    if driver_class is None:
        return {"applied": False, "reason": "IBScanUltimateDriver_missing"}
    if getattr(driver_class, "_fingerprint_edge_compat_patched", False):
        return {"applied": False, "reason": "already_patched"}

    def _load_library(self, lib_path):
        path = self._find_lib("libIBScanUltimate.so", lib_path)
        if path is None:
            module.logger.warning("libIBScanUltimate.so not found; driver will be non-functional")
            return
        try:
            self._lib = ctypes.cdll.LoadLibrary(path)
            self._fingerprint_edge_optional_symbols = _install_optional_ibscan_symbols(self._lib)
            self._setup_functions()
            module.logger.info("Loaded IBScanUltimate from %s", path)
        except OSError as exc:
            module.logger.error("Failed to load IBScanUltimate: %s", exc)
            self._lib = None

    driver_class._load_library = _load_library
    driver_class._fingerprint_edge_compat_patched = True
    return {
        "applied": True,
        "patches": ["optional_ibsu_beeper_control", "auto_runtime_path"],
    }


def _install_optional_ibscan_symbols(lib):
    installed = []
    if not hasattr(lib, "IBSU_BeeperControl") and hasattr(lib, "IBSU_SetBeeper"):
        set_beeper = lib.IBSU_SetBeeper
        set_beeper.argtypes = [
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_ulong,
            ctypes.c_ulong,
            ctypes.c_ulong,
            ctypes.c_ulong,
        ]
        set_beeper.restype = ctypes.c_int
        lib.IBSU_BeeperControl = _BeeperControlCompat(set_beeper)
        installed.append("IBSU_BeeperControl")
    return installed


class _BeeperControlCompat:
    def __init__(self, set_beeper):
        self._set_beeper = set_beeper
        self.argtypes = None
        self.restype = ctypes.c_int

    def __call__(self, handle, duration_ms, pattern, on_period, off_period):
        del on_period, off_period
        duration_units = max(1, min(200, int(round(float(duration_ms) / 25.0))))
        sound_tone = max(0, min(2, int(pattern)))
        return self._set_beeper(handle, 0, sound_tone, duration_units, 0, 0)


def _clear_ibscan_imports():
    for module_name in (
        "mdgt_edge.sensor.ibscan_driver",
        "mdgt_edge.sensor.ibscan_types",
    ):
        sys.modules.pop(module_name, None)


def _public_import_result(import_result):
    return {
        key: value
        for key, value in import_result.items()
        if key != "driver_class"
    }


def _capture_from_driver(driver, mode, capture_duration, wait_for_finger_timeout=0.0):
    observer = _CaptureObserver(driver)
    observer.install()
    try:
        if float(wait_for_finger_timeout or 0.0) > 0.0:
            outcome = _capture_after_finger_wait(
                driver=driver,
                observer=observer,
                mode=mode,
                capture_duration=float(capture_duration),
                wait_for_finger_timeout=float(wait_for_finger_timeout),
            )
            return _with_debug_preview(outcome, observer)

        if mode == "enroll" and hasattr(driver, "capture_image_for_enroll"):
            result = driver.capture_image_for_enroll(capture_duration=float(capture_duration))
        else:
            result = driver.capture_image()

        if bool(getattr(result, "success", False)):
            return _with_debug_preview(
                _CaptureOutcome(result=result, source="sdk_result", events=observer.as_dict()),
                observer,
            )

        snapshot = observer.snapshot_result()
        if snapshot is not None:
            return _with_debug_preview(
                _CaptureOutcome(
                    result=snapshot,
                    source="preview_snapshot_fallback",
                    events=observer.as_dict(),
                    fallback_reason=getattr(result, "error", "") or "SDK result callback did not produce a usable image",
                ),
                observer,
            )
        return _with_debug_preview(
            _CaptureOutcome(result=result, source="sdk_result", events=observer.as_dict()),
            observer,
        )
    finally:
        observer.restore()


def _with_debug_preview(outcome, observer):
    outcome.debug_preview = observer.debug_preview_snapshot()
    return outcome


def _capture_after_finger_wait(driver, observer, mode, capture_duration, wait_for_finger_timeout):
    low = getattr(driver, "driver", None)
    if low is None:
        return _CaptureOutcome(
            result=_FailureCaptureResult("Low-level IBScan driver is unavailable"),
            source="wait_for_finger",
            events=observer.as_dict(),
        )

    image_type = 2
    resolution = 500
    options = 1 if mode == "enroll" else 3
    start = time.time()
    try:
        low.begin_capture(image_type, resolution, options)
    except Exception as exc:
        return _CaptureOutcome(
            result=_FailureCaptureResult("Begin capture failed: {}: {}".format(type(exc).__name__, exc)),
            source="wait_for_finger",
            events=observer.as_dict(),
        )

    finger_seen_at = None
    while time.time() - start < wait_for_finger_timeout:
        if observer.snapshot_result() is not None:
            finger_seen_at = time.time()
            break
        time.sleep(0.1)

    if finger_seen_at is None:
        _cancel_capture_quietly(low)
        return _CaptureOutcome(
            result=_FailureCaptureResult("Finger wait timeout"),
            source="wait_for_finger",
            events=observer.as_dict(),
        )

    end_settle = finger_seen_at + max(0.0, capture_duration)
    while time.time() < end_settle:
        time.sleep(0.1)

    result_before_manual = observer.result_snapshot()
    if result_before_manual is not None:
        return _CaptureOutcome(result=result_before_manual, source="sdk_result_after_finger_wait", events=observer.as_dict())

    try:
        low.take_result_manually()
    except Exception:
        pass

    manual_start = time.time()
    while time.time() - manual_start < 5.0:
        result = observer.result_snapshot()
        if result is not None:
            return _CaptureOutcome(result=result, source="sdk_result_after_finger_wait", events=observer.as_dict())
        time.sleep(0.1)

    snapshot = observer.snapshot_result()
    if snapshot is not None:
        return _CaptureOutcome(
            result=snapshot,
            source="preview_snapshot_after_finger_wait",
            events=observer.as_dict(),
            fallback_reason="SDK result callback did not produce an image after finger wait",
        )

    _cancel_capture_quietly(low)
    return _CaptureOutcome(
        result=_FailureCaptureResult("Finger disappeared before capture"),
        source="wait_for_finger",
        events=observer.as_dict(),
    )


def _cancel_capture_quietly(low):
    try:
        low.cancel_capture()
    except Exception:
        pass


class _CaptureOutcome:
    def __init__(self, result, source, events, fallback_reason="", debug_preview=None):
        self.result = result
        self.source = source
        self.events = events
        self.fallback_reason = fallback_reason
        self.debug_preview = debug_preview


class _SnapshotCaptureResult:
    def __init__(
        self,
        image_data,
        width,
        height,
        resolution,
        quality_score,
        finger_count,
        error="",
    ):
        self.success = True
        self.image_data = image_data
        self.width = width
        self.height = height
        self.resolution = resolution
        self.quality_score = quality_score
        self.nfiq2_score = 0
        self.is_spoof = None
        self.finger_count = finger_count
        self.segment_images = ()
        self.segment_qualities = ()
        self.error = error


class _FailureCaptureResult:
    def __init__(self, error):
        self.success = False
        self.image_data = b""
        self.width = 0
        self.height = 0
        self.resolution = 0.0
        self.quality_score = 0.0
        self.nfiq2_score = 0
        self.is_spoof = None
        self.finger_count = 0
        self.segment_images = ()
        self.segment_qualities = ()
        self.error = error


class _CaptureObserver:
    def __init__(self, driver):
        self.low_level = getattr(driver, "driver", None)
        self.previous = {}
        self.installed = False
        self.preview_count = 0
        self.preview_samples = []
        self.latest_preview = None
        self.finger_count_events = []
        self.finger_quality_events = []
        self.result_events = []
        self.latest_result = None

    def install(self):
        low = self.low_level
        if low is None:
            return
        for name, wrapper in (
            ("on_preview", self._on_preview),
            ("on_finger_count", self._on_finger_count),
            ("on_finger_quality", self._on_finger_quality),
            ("on_result", self._on_result),
        ):
            self.previous[name] = getattr(low, name, None)
            setattr(low, name, wrapper)
        self.installed = True

    def restore(self):
        if not self.installed or self.low_level is None:
            return
        for name, callback in self.previous.items():
            try:
                setattr(self.low_level, name, callback)
            except Exception:
                pass

    def _on_preview(self, data, width, height):
        data = data or b""
        width = int(width or 0)
        height = int(height or 0)
        self.preview_count += 1
        stats = _raw_image_stats(data)
        event = {
            "bytes": len(data),
            "width": width,
            "height": height,
            "mean": stats["mean"],
            "stddev": stats["stddev"],
        }
        if len(self.preview_samples) < 5:
            self.preview_samples.append(event)
        if data and width > 0 and height > 0:
            self.latest_preview = {
                "data": bytes(data),
                "width": width,
                "height": height,
                "stats": stats,
            }
        previous = self.previous.get("on_preview")
        if previous:
            previous(data, width, height)

    def _on_finger_count(self, state):
        value = int(state)
        self.finger_count_events.append(value)
        previous = self.previous.get("on_finger_count")
        if previous:
            previous(state)

    def _on_finger_quality(self, qualities):
        values = [int(item) for item in (qualities or [])]
        self.finger_quality_events.append(values)
        previous = self.previous.get("on_finger_quality")
        if previous:
            previous(qualities)

    def _on_result(self, status, data, width, height, segments, finger_count):
        data = data or b""
        width = int(width or 0)
        height = int(height or 0)
        finger_count = int(finger_count or 0)
        segments = segments or ()
        self.result_events.append(
            {
                "status": int(status),
                "bytes": len(data),
                "width": width,
                "height": height,
                "segments": len(segments),
                "finger_count": finger_count,
            }
        )
        if int(status) == 0 and data and width > 0 and height > 0:
            stats = _raw_image_stats(data)
            self.latest_result = {
                "data": bytes(data),
                "width": width,
                "height": height,
                "stats": stats,
                "finger_count": finger_count,
            }
        previous = self.previous.get("on_result")
        if previous:
            previous(status, data, width, height, segments, finger_count)

    def snapshot_result(self):
        preview = self.latest_preview
        if not preview:
            return None
        stats = preview["stats"]
        if not _preview_has_finger(stats, self.finger_count_events, self.finger_quality_events):
            return None
        return _SnapshotCaptureResult(
            image_data=preview["data"],
            width=preview["width"],
            height=preview["height"],
            resolution=500.0,
            quality_score=stats["stddev"],
            finger_count=1,
            error="preview snapshot fallback",
        )

    def result_snapshot(self):
        result = self.latest_result
        if not result:
            return None
        return _SnapshotCaptureResult(
            image_data=result["data"],
            width=result["width"],
            height=result["height"],
            resolution=500.0,
            quality_score=result["stats"]["stddev"],
            finger_count=result["finger_count"],
            error="sdk result callback",
        )

    def debug_preview_snapshot(self):
        preview = self.latest_preview
        if not preview:
            return None
        return {
            "data": preview["data"],
            "width": preview["width"],
            "height": preview["height"],
            "stats": preview["stats"],
        }

    def as_dict(self):
        latest = None
        if self.latest_preview:
            latest = {
                "bytes": len(self.latest_preview["data"]),
                "width": self.latest_preview["width"],
                "height": self.latest_preview["height"],
                "mean": self.latest_preview["stats"]["mean"],
                "stddev": self.latest_preview["stats"]["stddev"],
            }
        return {
            "preview_count": self.preview_count,
            "preview_samples": self.preview_samples,
            "latest_preview": latest,
            "finger_count_events": self.finger_count_events[-20:],
            "finger_quality_events": self.finger_quality_events[-20:],
            "result_events": self.result_events[-20:],
        }


def _preview_has_finger(stats, finger_count_events, finger_quality_events):
    if stats["bytes"] <= 0 or stats["stddev"] < 8.0:
        return False
    if stats["mean"] > 252.0:
        return False
    if any(value == 0 for value in finger_count_events):
        return True
    for qualities in finger_quality_events:
        if any(value in (1, 2, 3) for value in qualities):
            return True
    return not finger_count_events and not finger_quality_events


def _raw_image_stats(data):
    data = data or b""
    if not data:
        return {"bytes": 0, "mean": 0.0, "stddev": 0.0}
    step = max(1, len(data) // 10000)
    sample = data[::step]
    count = len(sample)
    mean = sum(sample) / float(count)
    variance = sum((value - mean) ** 2 for value in sample) / float(count)
    return {
        "bytes": len(data),
        "mean": float(mean),
        "stddev": float(variance ** 0.5),
    }


def _capture_result_payload(result):
    return {
        "success": bool(getattr(result, "success", False)),
        "width": int(getattr(result, "width", 0) or 0),
        "height": int(getattr(result, "height", 0) or 0),
        "resolution": float(getattr(result, "resolution", 0.0) or 0.0),
        "quality_score": float(getattr(result, "quality_score", 0.0) or 0.0),
        "nfiq2_score": int(getattr(result, "nfiq2_score", 0) or 0),
        "is_spoof": getattr(result, "is_spoof", None),
        "finger_count": int(getattr(result, "finger_count", 0) or 0),
        "image_bytes": len(getattr(result, "image_data", b"") or b""),
        "segment_count": len(getattr(result, "segment_images", ()) or ()),
        "segment_qualities": list(getattr(result, "segment_qualities", ()) or ()),
        "error": getattr(result, "error", ""),
    }


def _get_device_info(driver):
    try:
        if hasattr(driver, "get_device_description"):
            return driver.get_device_description()
        info = driver.get_info()
        return {
            "name": getattr(info, "name", ""),
            "vendor_id": getattr(info, "vendor_id", None),
            "product_id": getattr(info, "product_id", None),
            "serial_number": getattr(info, "serial_number", ""),
            "firmware_version": getattr(info, "firmware_version", ""),
        }
    except Exception as exc:
        return {"error": "{}: {}".format(type(exc).__name__, exc)}


def _resolve_output_path(output_image, output_dir, subject_id, finger_id):
    if output_image:
        return Path(output_image)
    directory = Path(output_dir or "./captures")
    subject = subject_id or "unknown"
    finger = finger_id or "unknown"
    stamp = time.strftime("%Y%m%d-%H%M%S")
    return directory / "{}_{}_ibscan_{}.pgm".format(subject, finger, stamp)
