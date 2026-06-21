import base64
import json
import os
import subprocess
from pathlib import Path

from PyQt5.QtCore import QThread, pyqtSignal


class SensorStreamService(QThread):
    """Qt thread that reads IBScan preview frames from a Python 3.8 subprocess."""

    preview_frame = pyqtSignal(object)
    finger_count_changed = pyqtSignal(int)
    finger_quality_changed = pyqtSignal(object)
    device_opened = pyqtSignal(object)
    status_changed = pyqtSignal(str)
    error_occurred = pyqtSignal(str)

    def __init__(
        self,
        project_root,
        python_executable,
        driver_root=None,
        fps=3.0,
        max_width=560,
        max_height=420,
        parent=None,
    ):
        super().__init__(parent)
        self.project_root = Path(project_root).expanduser().resolve()
        self.python_executable = str(python_executable)
        self.driver_root = str(driver_root) if driver_root else ""
        self.fps = float(fps)
        self.max_width = int(max_width)
        self.max_height = int(max_height)
        self._running = False
        self._process = None

    def stop(self, timeout=3.0):
        self._running = False
        process = self._process
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=float(timeout))
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=1)

    def run(self):
        self._running = True
        command = [
            self.python_executable,
            "-m",
            "fingerprint_edge.sensor_stream_jsonl",
            "--fps",
            str(self.fps),
            "--max-width",
            str(self.max_width),
            "--max-height",
            str(self.max_height),
        ]
        if self.driver_root:
            command += ["--driver-root", self.driver_root]

        env = os.environ.copy()
        src_path = str(self.project_root / "src")
        current_pythonpath = env.get("PYTHONPATH")
        env["PYTHONPATH"] = src_path if not current_pythonpath else src_path + os.pathsep + current_pythonpath
        env.setdefault("MDGT_IBSCAN_LIB_DIR", "/opt/IBScanUltimate/lib")

        try:
            self._process = subprocess.Popen(
                command,
                cwd=str(self.project_root),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                universal_newlines=True,
                bufsize=1,
            )
            assert self._process.stdout is not None
            while self._running:
                line = self._process.stdout.readline()
                if not line:
                    break
                self._handle_line(line)
            returncode = self._process.poll()
            if returncode is None:
                self._process.terminate()
                try:
                    self._process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self._process.kill()
            elif returncode not in (0, None):
                stderr = ""
                if self._process.stderr is not None:
                    stderr = self._process.stderr.read().strip()
                if stderr:
                    self.error_occurred.emit(stderr[-2000:])
        except Exception as exc:
            self.error_occurred.emit("{}: {}".format(type(exc).__name__, exc))
        finally:
            self._running = False
            self._process = None
            self.status_changed.emit("Preview stopped")

    def _handle_line(self, line):
        try:
            payload = json.loads(line)
        except ValueError:
            return

        kind = payload.get("type")
        if kind == "frame":
            image_base64 = payload.pop("image_base64", "")
            payload["data"] = base64.b64decode(image_base64.encode("ascii")) if image_base64 else b""
            self.preview_frame.emit(payload)
        elif kind == "finger_count":
            self.finger_count_changed.emit(int(payload.get("count") or 0))
        elif kind == "finger_quality":
            self.finger_quality_changed.emit(payload.get("qualities") or [])
        elif kind == "device":
            self.device_opened.emit(payload)
        elif kind == "status":
            self.status_changed.emit(payload.get("message", ""))
        elif kind == "error":
            self.error_occurred.emit(payload.get("message", "unknown stream error"))
