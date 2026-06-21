import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path


class EdgeCliError(RuntimeError):
    def __init__(self, message, command=None, stdout="", stderr="", returncode=None):
        super().__init__(message)
        self.command = command or []
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode


class EdgeCliClient:
    def __init__(
        self,
        project_root=None,
        python_executable=None,
        state_dir=None,
        artifact_dir=None,
        flare_root=None,
        flare_python=None,
        work_dir=None,
        gpu_id=None,
        flare_num_workers=None,
        flare_batch_size=None,
        driver_root=None,
        output_dir=None,
        wait_for_finger_timeout=None,
        recognition_backend=None,
        jetson_trt_python=None,
        jetson_trt_worker_root=None,
        jetson_trt_engine=None,
        jetson_trt_service_url=None,
        env=None,
    ):
        self.project_root = Path(project_root or _find_project_root()).resolve()
        self.python_executable = python_executable or os.environ.get("FINGERPRINT_EDGE_CLI_PYTHON") or _default_cli_python()
        self.state_dir = Path(state_dir or os.environ.get("FINGERPRINT_EDGE_STATE_DIR", "~/fingerprint-edge-state")).expanduser()
        self.artifact_dir = Path(
            artifact_dir or os.environ.get("FINGERPRINT_EDGE_ARTIFACT_DIR", "~/fingerprint-edge-artifacts/flare-onnx-v0")
        ).expanduser()
        self.flare_root = Path(flare_root or os.environ.get("FLARE_ROOT", "~/infer_FLARE")).expanduser()
        self.flare_python = Path(
            flare_python or os.environ.get("FLARE_PYTHON_BIN", "~/fingerprint-edge-flare-venv/bin/python")
        ).expanduser()
        self.work_dir = Path(work_dir or os.environ.get("FINGERPRINT_EDGE_FLARE_WORK_DIR", "~/fingerprint-flare-work-offline-ui")).expanduser()
        self.gpu_id = gpu_id or os.environ.get("GPU_ID", "0")
        self.flare_num_workers = int(flare_num_workers if flare_num_workers is not None else os.environ.get("FLARE_NUM_WORKERS", "0"))
        self.flare_batch_size = int(flare_batch_size if flare_batch_size is not None else os.environ.get("FLARE_BATCH_SIZE", "32"))
        self.match_timeout_seconds = int(os.environ.get("FLARE_TIMEOUT_SECONDS", "240"))
        self.recognition_backend = recognition_backend or os.environ.get("FINGERPRINT_EDGE_RECOGNITION_BACKEND", "jetson_trt")
        self.jetson_trt_python = Path(
            jetson_trt_python or os.environ.get("JETSON_TRT_PYTHON_BIN", "~/fingerprint-jetson-nano/venv/bin/python")
        ).expanduser()
        self.jetson_trt_worker_root = Path(
            jetson_trt_worker_root or os.environ.get("JETSON_TRT_WORKER_ROOT", "~/fingerprint-jetson-nano")
        ).expanduser()
        self.jetson_trt_engine = Path(
            jetson_trt_engine
            or os.environ.get(
                "JETSON_TRT_ENGINE",
                "~/fingerprint-edge-artifacts/jetson-trt-v0/embedding/embedding_v2_fp16.engine",
            )
        ).expanduser()
        self.jetson_trt_timeout_seconds = int(os.environ.get("JETSON_TRT_TIMEOUT_SECONDS", "90"))
        self.jetson_trt_service_url = (
            jetson_trt_service_url
            if jetson_trt_service_url is not None
            else os.environ.get("JETSON_TRT_SERVICE_URL", "http://127.0.0.1:8765")
        )
        self.jetson_trt_service_timeout_seconds = float(os.environ.get("JETSON_TRT_SERVICE_TIMEOUT_SECONDS", "45"))
        self.driver_root = Path(
            driver_root or os.environ.get("IBSCAN_DRIVER_ROOT", "~/SDK-Fingerprint-sensor/jetson-nano-fingerpint")
        ).expanduser()
        self.output_dir = Path(output_dir or os.environ.get("FINGERPRINT_EDGE_CAPTURE_DIR", "~/fingerprint-edge-sensor-captures")).expanduser()
        self.wait_for_finger_timeout = float(
            wait_for_finger_timeout
            if wait_for_finger_timeout is not None
            else os.environ.get("FINGERPRINT_EDGE_WAIT_FOR_FINGER_TIMEOUT", "0")
        )
        self.env = dict(env or {})

    def status(self):
        args = [
            "edge-status",
            "--mode",
            "offline_standalone",
            "--state-dir",
            str(self.state_dir),
            "--artifact-dir",
            str(self.artifact_dir),
            "--flare-root",
            str(self.flare_root),
            "--flare-python",
            str(self.flare_python),
        ]
        return self._run_json(args, timeout=45)

    def sensor_probe(self):
        return self._run_json(["sensor-probe"], timeout=20)

    def sensor_capture(self, subject_id, finger_id, mode="enroll", capture_duration=4.0):
        args = [
            "sensor-capture",
            "--driver-root",
            str(self.driver_root),
            "--mode",
            mode,
            "--capture-duration",
            str(capture_duration),
            "--wait-for-finger-timeout",
            str(self.wait_for_finger_timeout),
            "--output-dir",
            str(self.output_dir),
            "--state-dir",
            str(self.state_dir),
            "--subject-id",
            subject_id,
            "--finger-id",
            finger_id,
        ]
        return self._run_json(args, timeout=max(30, int(capture_duration + self.wait_for_finger_timeout) + 25))

    def sensor_capture_probe(self, mode="verify", capture_duration=4.0):
        args = [
            "sensor-capture",
            "--driver-root",
            str(self.driver_root),
            "--mode",
            mode,
            "--capture-duration",
            str(capture_duration),
            "--wait-for-finger-timeout",
            str(self.wait_for_finger_timeout),
            "--output-dir",
            str(self.output_dir),
        ]
        return self._run_json(args, timeout=max(30, int(capture_duration + self.wait_for_finger_timeout) + 25))

    def list_enrollments(self):
        return self._run_json(["list-enrollments", "--state-dir", str(self.state_dir)], timeout=15)

    def match_probe(self, probe_image, top_k=5, subject_id=None, finger_id=None):
        if self.recognition_backend == "jetson_trt":
            return self.jetson_trt_match_probe(
                probe_image=probe_image,
                top_k=top_k,
                subject_id=subject_id,
                finger_id=finger_id,
            )
        args = [
            "match",
            "--state-dir",
            str(self.state_dir),
            "--probe-image",
            str(Path(probe_image).expanduser()),
            "--flare-root",
            str(self.flare_root),
            "--work-dir",
            str(self.work_dir),
            "--gpu",
            str(self.gpu_id),
            "--top-k",
            str(top_k),
            "--flare-num-workers",
            str(self.flare_num_workers),
            "--flare-batch-size",
            str(self.flare_batch_size),
            "--timeout-seconds",
            str(self.match_timeout_seconds),
            "--keep-work",
        ]
        if subject_id:
            args.extend(["--subject-id", str(subject_id)])
        if finger_id:
            args.extend(["--finger-id", str(finger_id)])
        return self._run_json(args, timeout=240, python_executable=str(self.flare_python))

    def jetson_trt_match_probe(self, probe_image, top_k=5, subject_id=None, finger_id=None):
        service_result = self._try_jetson_trt_service(probe_image, top_k, subject_id, finger_id)
        if service_result is not None:
            return service_result
        args = [
            "jetson-trt-match",
            "--state-dir",
            str(self.state_dir),
            "--probe-image",
            str(Path(probe_image).expanduser()),
            "--engine",
            str(self.jetson_trt_engine),
            "--worker-root",
            str(self.jetson_trt_worker_root),
            "--top-k",
            str(top_k),
        ]
        if subject_id:
            args.extend(["--subject-id", str(subject_id)])
        if finger_id:
            args.extend(["--finger-id", str(finger_id)])
        return self._run_json(
            args,
            timeout=self.jetson_trt_timeout_seconds,
            python_executable=str(self.jetson_trt_python),
        )

    def _try_jetson_trt_service(self, probe_image, top_k=5, subject_id=None, finger_id=None):
        if not self.jetson_trt_service_url:
            return None
        payload = {
            "state_dir": str(self.state_dir),
            "probe_image": str(Path(probe_image).expanduser()),
            "engine": str(self.jetson_trt_engine),
            "worker_root": str(self.jetson_trt_worker_root),
            "top_k": int(top_k),
        }
        if subject_id:
            payload["subject_id"] = str(subject_id)
        if finger_id:
            payload["finger_id"] = str(finger_id)
        request = urllib.request.Request(
            self.jetson_trt_service_url.rstrip("/") + "/match",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.jetson_trt_service_timeout_seconds) as response:
                data = response.read().decode("utf-8")
        except (urllib.error.URLError, urllib.error.HTTPError, OSError):
            return None
        result = json.loads(data)
        result.setdefault("transport", "jetson_trt_service")
        return result

    def _run_json(self, args, timeout, python_executable=None):
        executable = python_executable or self.python_executable
        command = [
            executable,
            "-m",
            "fingerprint_edge.cli",
        ] + list(args)
        env = os.environ.copy()
        env.update(self.env)
        src_path = str(self.project_root / "src")
        current_pythonpath = env.get("PYTHONPATH")
        env["PYTHONPATH"] = src_path if not current_pythonpath else src_path + os.pathsep + current_pythonpath
        env.setdefault("MDGT_IBSCAN_LIB_DIR", "/opt/IBScanUltimate/lib")

        process = subprocess.run(
            command,
            cwd=str(self.project_root),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            universal_newlines=True,
        )
        parsed = _parse_json_output(process.stdout)
        if process.returncode != 0 and parsed is None:
            raise EdgeCliError(
                "CLI command failed",
                command=command,
                stdout=process.stdout,
                stderr=process.stderr,
                returncode=process.returncode,
            )
        if parsed is None:
            raise EdgeCliError(
                "CLI command did not return JSON",
                command=command,
                stdout=process.stdout,
                stderr=process.stderr,
                returncode=process.returncode,
            )
        if process.returncode != 0:
            parsed.setdefault("_command_failed", True)
            parsed.setdefault("_stderr", process.stderr.strip())
            parsed.setdefault("_returncode", process.returncode)
        return parsed


def _parse_json_output(output):
    output = (output or "").strip()
    if not output:
        return None
    try:
        return json.loads(output)
    except ValueError:
        start = output.find("{")
        end = output.rfind("}")
        if start >= 0 and end > start:
            return json.loads(output[start : end + 1])
    return None


def _find_project_root():
    current = Path(__file__).resolve()
    for parent in current.parents:
        if (parent / "pyproject.toml").is_file() and (parent / "src" / "fingerprint_edge").is_dir():
            return parent
    return Path.cwd()


def _default_cli_python():
    if sys.version_info >= (3, 7):
        return sys.executable
    for candidate in ("/usr/bin/python3.8", "python3.8", "python3"):
        resolved = shutil.which(candidate) if "/" not in candidate else candidate
        if resolved and Path(resolved).exists():
            return resolved
    return sys.executable
