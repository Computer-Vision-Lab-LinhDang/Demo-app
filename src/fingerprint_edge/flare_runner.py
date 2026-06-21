import csv
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from .edge_store import Enrollment


class FlareExecutionError(RuntimeError):
    def __init__(self, message, command, stdout, stderr):
        self.command = command
        self.stdout = stdout
        self.stderr = stderr
        super().__init__(message)

    def as_dict(self):
        return {
            "error": str(self),
            "command": self.command,
            "stdout_tail": self.stdout[-4000:],
            "stderr_tail": self.stderr[-4000:],
        }


class MatchCandidate:
    def __init__(self, enrollment, score, gallery_file):
        self.enrollment = enrollment
        self.score = score
        self.gallery_file = gallery_file

    def as_dict(self):
        return {
            "score": self.score,
            "gallery_file": self.gallery_file,
            "enrollment": self.enrollment.as_dict(),
        }


class FlareRunner:
    """Thin adapter around the current FLARE batch inference scripts."""

    def __init__(
        self,
        flare_root,
        python_executable=None,
        gpu="0",
        pose="VotingPose",
        num_workers=None,
        batch_size=None,
    ):
        self.flare_root = Path(flare_root).expanduser().resolve()
        self.python_executable = python_executable or sys.executable
        self.gpu = gpu
        self.pose = pose
        self.num_workers = num_workers
        self.batch_size = batch_size

    def match(
        self,
        probe_image,
        gallery,
        work_root=None,
        keep_work=False,
        top_k=5,
        timeout_seconds=None,
    ):
        self._validate()
        if not gallery:
            raise ValueError("No enrolled gallery samples are available for matching.")

        probe = Path(probe_image).expanduser().resolve()
        if not probe.is_file():
            raise FileNotFoundError(f"Probe image does not exist: {probe}")

        run_dir = self._make_run_dir(work_root)
        started = time.time()
        commands = []
        try:
            file_map = self._prepare_dataset(run_dir, probe, gallery)
            if self.pose != "VotingPose":
                raise ValueError("MVP wrapper currently supports pose='VotingPose'.")
            python_shim = self._prepare_python_shim(run_dir)
            script_root = self._prepare_script_shim(run_dir)

            pose_command = [
                self.python_executable,
                str(script_root / "extract_VotingPose.py"),
                "-f",
                str(run_dir),
                "-g",
                self.gpu,
            ]
            commands.append(self._run(pose_command, timeout_seconds, python_shim))

            fdd_command = [
                self.python_executable,
                str(script_root / "extract_FDD.py"),
                "-f",
                str(run_dir),
                "-g",
                self.gpu,
                "-p",
                self.pose,
            ]
            commands.append(self._run(fdd_command, timeout_seconds, python_shim))

            candidates = self._read_scores(run_dir, file_map)
            candidates.sort(key=lambda candidate: candidate.score, reverse=True)
            elapsed = time.time() - started
            return {
                "model": "FLARE/FDD",
                "pose": self.pose,
                "probe_image": str(probe),
                "work_dir": str(run_dir),
                "kept_work_dir": keep_work,
                "elapsed_seconds": elapsed,
                "runtime_options": {
                    "num_workers": self.num_workers,
                    "batch_size": self.batch_size,
                    "script_root": str(script_root),
                },
                "top_k": [candidate.as_dict() for candidate in candidates[:top_k]],
                "all_candidates": [candidate.as_dict() for candidate in candidates],
                "commands": commands,
            }
        finally:
            if not keep_work:
                shutil.rmtree(run_dir, ignore_errors=True)

    def _validate(self):
        required = [
            self.flare_root / "extract_VotingPose.py",
            self.flare_root / "extract_FDD.py",
            self.flare_root / "model_weights" / "VotingPose.pth",
            self.flare_root / "model_weights" / "desc_model.pth.tar",
            self.flare_root / "model_weights" / "desc_configs.yaml",
        ]
        missing = [str(path) for path in required if not path.exists()]
        if missing:
            raise FileNotFoundError("Missing FLARE files: " + ", ".join(missing))

    @staticmethod
    def _make_run_dir(work_root):
        if work_root is None:
            return Path(tempfile.mkdtemp(prefix="fingerprint-flare-"))
        root = Path(work_root).expanduser().resolve()
        root.mkdir(parents=True, exist_ok=True)
        return Path(tempfile.mkdtemp(prefix="run-", dir=root))

    def _prepare_dataset(
        self,
        run_dir,
        probe,
        gallery,
    ):
        query_dir = run_dir / "image" / "query"
        gallery_dir = run_dir / "image" / "gallery"
        query_dir.mkdir(parents=True, exist_ok=True)
        gallery_dir.mkdir(parents=True, exist_ok=True)

        probe_suffix = _flare_safe_suffix(probe)
        self._stage_flare_image(probe, query_dir / f"probe{probe_suffix}")
        file_map = {}
        used_names = set()
        for enrollment in gallery:
            src = enrollment.sample_path.expanduser().resolve()
            if not src.is_file():
                raise FileNotFoundError(f"Enrollment sample does not exist: {src}")
            base = _safe_file_stem(
                f"{enrollment.subject_id}__{enrollment.finger_id}__{enrollment.id}"
            )
            suffix = _flare_safe_suffix(src)
            filename = f"{base}{suffix}"
            counter = 2
            while filename in used_names:
                filename = f"{base}_{counter}{suffix}"
                counter += 1
            used_names.add(filename)
            self._stage_flare_image(src, gallery_dir / filename)
            file_map[f"{Path(filename).stem}.pkl"] = enrollment
        return file_map

    @staticmethod
    def _link_or_copy(src, dst):
        if dst.exists() or dst.is_symlink():
            dst.unlink()
        try:
            dst.symlink_to(src)
        except OSError:
            shutil.copy2(src, dst)

    def _stage_flare_image(self, src, dst):
        if src.suffix.lower() == ".pgm":
            _convert_pgm_to_bmp(src, dst)
        else:
            self._link_or_copy(src, dst)

    def _prepare_python_shim(self, run_dir):
        """Avoid collisions with third-party packages named like FLARE folders."""
        shim_root = run_dir / "_pyshim"
        datasets_pkg = shim_root / "datasets"
        datasets_pkg.mkdir(parents=True, exist_ok=True)
        (datasets_pkg / "__init__.py").write_text(
            "from . import FPdataset\n__all__ = ['FPdataset']\n",
            encoding="utf-8",
        )
        target = datasets_pkg / "FPdataset.py"
        if target.exists() or target.is_symlink():
            target.unlink()
        self._link_or_copy(self.flare_root / "datasets" / "FPdataset.py", target)
        return shim_root

    def _prepare_script_shim(self, run_dir):
        if self.num_workers is None and self.batch_size is None:
            return self.flare_root
        script_root = run_dir / "_flare_scripts"
        script_root.mkdir(parents=True, exist_ok=True)

        voting_pose = (self.flare_root / "extract_VotingPose.py").read_text(encoding="utf-8")
        voting_pose = voting_pose.replace(
            "batch_size=32, shuffle=False,\n                    num_workers=16, pin_memory=True)",
            "batch_size=int(os.environ.get(\"FLARE_BATCH_SIZE\", \"32\")), shuffle=False,\n"
            "                    num_workers=int(os.environ.get(\"FLARE_NUM_WORKERS\", \"16\")), "
            "pin_memory=os.environ.get(\"FLARE_PIN_MEMORY\", \"1\") != \"0\")",
        )
        (script_root / "extract_VotingPose.py").write_text(voting_pose, encoding="utf-8")

        fdd = (self.flare_root / "extract_FDD.py").read_text(encoding="utf-8")
        fdd = fdd.replace(
            "batch_size=config.DATASET.BATCH_SIZE, shuffle=False,\n                    num_workers=config.DATASET.NUM_WORKERS, pin_memory=True)",
            "batch_size=int(os.environ.get(\"FLARE_BATCH_SIZE\", config.DATASET.BATCH_SIZE)), shuffle=False,\n"
            "                    num_workers=int(os.environ.get(\"FLARE_NUM_WORKERS\", config.DATASET.NUM_WORKERS)), "
            "pin_memory=os.environ.get(\"FLARE_PIN_MEMORY\", \"1\") != \"0\")",
        )
        (script_root / "extract_FDD.py").write_text(fdd, encoding="utf-8")
        return script_root

    def _run(
        self,
        command,
        timeout_seconds,
        python_shim,
    ):
        started = time.time()
        env = dict(os.environ)
        env["CUDA_VISIBLE_DEVICES"] = self.gpu
        if self.num_workers is not None:
            env["FLARE_NUM_WORKERS"] = str(self.num_workers)
        if self.batch_size is not None:
            env["FLARE_BATCH_SIZE"] = str(self.batch_size)
        python_paths = [str(python_shim), str(self.flare_root)]
        if env.get("PYTHONPATH"):
            python_paths.append(env["PYTHONPATH"])
        env["PYTHONPATH"] = os.pathsep.join(python_paths)
        completed = subprocess.run(
            command,
            cwd=self.flare_root,
            env=env,
            universal_newlines=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout_seconds,
            check=False,
        )
        elapsed = time.time() - started
        command_result = {
            "command": command,
            "returncode": completed.returncode,
            "elapsed_seconds": elapsed,
            "stdout_tail": completed.stdout[-2000:],
            "stderr_tail": completed.stderr[-2000:],
        }
        if completed.returncode != 0:
            raise FlareExecutionError(
                f"FLARE command failed with exit code {completed.returncode}",
                command,
                completed.stdout,
                completed.stderr,
            )
        return command_result

    def _read_scores(
        self,
        run_dir,
        file_map,
    ):
        score_csv = run_dir / "FDD_feat_VotingPose" / "score_FDD.csv"
        if not score_csv.is_file():
            raise FileNotFoundError(f"FLARE score file not found: {score_csv}")
        with score_csv.open("r", newline="") as handle:
            rows = list(csv.reader(handle))
        if len(rows) < 2:
            raise ValueError(f"FLARE score file is empty: {score_csv}")
        headers = rows[0][1:]
        score_row = next((row for row in rows[1:] if row and row[0] == "probe.pkl"), None)
        if score_row is None:
            score_row = rows[1]
        candidates = []
        for gallery_file, raw_score in zip(headers, score_row[1:]):
            enrollment = file_map.get(gallery_file)
            if enrollment is None:
                continue
            candidates.append(
                MatchCandidate(
                    enrollment=enrollment,
                    score=float(raw_score),
                    gallery_file=gallery_file,
                )
            )
        return candidates


def to_pretty_json(payload):
    return json.dumps(payload, indent=2, sort_keys=True)


def _safe_file_stem(value):
    safe = []
    for char in value:
        if char.isalnum() or char in ("-", "_", "."):
            safe.append(char)
        else:
            safe.append("_")
    return "".join(safe).strip("._") or "sample"


def _flare_safe_suffix(path):
    suffix = path.suffix.lower()
    if suffix == ".pgm":
        return ".bmp"
    return suffix or ".png"


def _convert_pgm_to_bmp(src, dst):
    width, height, pixels = _read_p5_pgm(src)
    dst = Path(dst)
    if dst.exists() or dst.is_symlink():
        dst.unlink()
    dst.parent.mkdir(parents=True, exist_ok=True)

    row_stride = ((width + 3) // 4) * 4
    padding = b"\x00" * (row_stride - width)
    palette = b"".join(struct.pack("<BBBB", value, value, value, 0) for value in range(256))
    pixel_rows = []
    for row in range(height - 1, -1, -1):
        start = row * width
        pixel_rows.append(pixels[start : start + width] + padding)
    pixel_data = b"".join(pixel_rows)

    file_header_size = 14
    dib_header_size = 40
    pixel_offset = file_header_size + dib_header_size + len(palette)
    file_size = pixel_offset + len(pixel_data)
    with dst.open("wb") as handle:
        handle.write(b"BM")
        handle.write(struct.pack("<IHHI", file_size, 0, 0, pixel_offset))
        handle.write(
            struct.pack(
                "<IiiHHIIiiII",
                dib_header_size,
                width,
                height,
                1,
                8,
                0,
                len(pixel_data),
                0,
                0,
                256,
                0,
            )
        )
        handle.write(palette)
        handle.write(pixel_data)


def _read_p5_pgm(path):
    data = Path(path).read_bytes()
    index = 0

    def next_token():
        nonlocal index
        while index < len(data):
            byte = data[index]
            if byte == 35:
                while index < len(data) and data[index] not in b"\r\n":
                    index += 1
            elif chr(byte).isspace():
                index += 1
            else:
                break
        start = index
        while index < len(data) and not chr(data[index]).isspace():
            index += 1
        if start == index:
            raise ValueError("Invalid PGM header in {}".format(path))
        return data[start:index].decode("ascii")

    magic = next_token()
    if magic != "P5":
        raise ValueError("Only binary P5 PGM is supported for FLARE staging: {}".format(path))
    width = int(next_token())
    height = int(next_token())
    maxval = int(next_token())
    if maxval != 255:
        raise ValueError("Only 8-bit PGM is supported for FLARE staging: {}".format(path))
    while index < len(data) and chr(data[index]).isspace():
        index += 1
    expected = width * height
    pixels = data[index : index + expected]
    if len(pixels) != expected:
        raise ValueError("PGM pixel data is truncated: {}".format(path))
    return width, height, pixels
