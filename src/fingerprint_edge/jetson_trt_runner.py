import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np


class JetsonTrtExecutionError(RuntimeError):
    def __init__(self, message, payload=None):
        super().__init__(message)
        self.payload = payload or {}

    def as_dict(self):
        payload = dict(self.payload)
        payload.setdefault("ok", False)
        payload.setdefault("error", str(self))
        return payload


class JetsonTrtRunner:
    def __init__(self, worker_root, engine_path):
        self.worker_root = Path(worker_root).expanduser().resolve()
        self.engine_path = Path(engine_path).expanduser().resolve()
        self._backend = None
        self._target_size = None

    def match(self, probe_image, gallery, top_k=5, cache_dir=None, use_cache=True):
        started = time.time()
        backend = self._load_backend()
        target_size = self._target_size or _backend_image_size(backend)
        self._target_size = target_size
        probe_embedding = backend.infer_image(load_grayscale_image(probe_image, target_size))
        cached_gallery, cache_stats = self._load_gallery_embeddings(
            backend=backend,
            target_size=target_size,
            gallery=gallery,
            cache_dir=cache_dir,
            use_cache=use_cache,
        )

        rows = []
        for enrollment, embedding in cached_gallery:
            score = float(np.dot(probe_embedding.reshape(-1), embedding.reshape(-1)))
            rows.append(
                {
                    "score": score,
                    "enrollment": enrollment.as_dict(),
                }
            )

        rows.sort(key=lambda item: item["score"], reverse=True)
        return {
            "ok": True,
            "backend": "jetson_trt",
            "engine": str(self.engine_path),
            "worker_root": str(self.worker_root),
            "probe_image": str(Path(probe_image).expanduser()),
            "gallery_size": len(gallery),
            "cache": cache_stats,
            "top_k": rows[: int(top_k)],
            "elapsed_seconds": time.time() - started,
        }

    def _load_backend(self):
        if self._backend is not None:
            return self._backend
        if not self.worker_root.is_dir():
            raise JetsonTrtExecutionError(
                "Jetson TensorRT worker root does not exist",
                {"worker_root": str(self.worker_root)},
            )
        if not self.engine_path.is_file():
            raise JetsonTrtExecutionError(
                "Jetson TensorRT engine does not exist",
                {"engine": str(self.engine_path)},
            )

        worker_root = str(self.worker_root)
        if worker_root not in sys.path:
            sys.path.insert(0, worker_root)
        from app.pipeline.inference_engine import TensorRTBackend

        backend = TensorRTBackend()
        if not backend.load(str(self.engine_path)):
            raise JetsonTrtExecutionError(
                "Failed to load Jetson TensorRT engine",
                {"engine": str(self.engine_path)},
            )
        self._backend = backend
        return backend

    def _load_gallery_embeddings(self, backend, target_size, gallery, cache_dir, use_cache):
        if not use_cache or cache_dir is None:
            rows = []
            for enrollment in gallery:
                sample_path = Path(enrollment.sample_path).expanduser()
                if not sample_path.is_file():
                    continue
                rows.append((enrollment, backend.infer_image(load_grayscale_image(sample_path, target_size))))
            return rows, {
                "enabled": False,
                "hits": 0,
                "misses": len(rows),
                "path": None,
            }

        cache = GalleryEmbeddingCache(cache_dir, self.engine_path)
        return cache.load_or_extract(backend, target_size, gallery)


class GalleryEmbeddingCache:
    def __init__(self, cache_dir, engine_path):
        self.cache_dir = Path(cache_dir).expanduser().resolve()
        self.engine_path = Path(engine_path).expanduser().resolve()
        self.engine_key = sha256_file(self.engine_path)
        self.model_dir = self.cache_dir / "jetson_trt" / "{}-{}".format(
            safe_stem(self.engine_path.stem),
            self.engine_key[:12],
        )
        self.manifest_path = self.model_dir / "gallery_manifest.json"
        self.arrays_path = self.model_dir / "gallery_embeddings.npz"

    def load_or_extract(self, backend, target_size, gallery):
        manifest, arrays = self._read()
        entries = manifest.get("entries", {})
        output = []
        updated_entries = {}
        updated_arrays = {}
        hits = 0
        misses = 0

        for enrollment in gallery:
            sample_path = Path(enrollment.sample_path).expanduser()
            if not sample_path.is_file():
                continue
            key = enrollment_cache_key(enrollment, sample_path)
            array_name = "e_{}".format(hashlib.sha1(enrollment.id.encode("utf-8")).hexdigest())
            entry = entries.get(enrollment.id)
            embedding = None
            if entry and entry.get("key") == key and entry.get("array") in arrays:
                embedding = arrays[entry["array"]].astype(np.float32)
                hits += 1
            else:
                embedding = backend.infer_image(load_grayscale_image(sample_path, target_size))
                misses += 1
            output.append((enrollment, embedding))
            updated_entries[enrollment.id] = {
                "key": key,
                "array": array_name,
                "enrollment": enrollment.as_dict(),
            }
            updated_arrays[array_name] = embedding.astype(np.float32)

        if misses or updated_entries != entries:
            self._write(updated_entries, updated_arrays)

        return output, {
            "enabled": True,
            "hits": hits,
            "misses": misses,
            "manifest": str(self.manifest_path),
            "arrays": str(self.arrays_path),
            "engine_sha256": self.engine_key,
        }

    def _read(self):
        if not self.manifest_path.is_file() or not self.arrays_path.is_file():
            return {}, {}
        try:
            manifest = json.loads(self.manifest_path.read_text())
            if manifest.get("engine_sha256") != self.engine_key:
                return {}, {}
            loaded = np.load(str(self.arrays_path))
            arrays = {name: loaded[name] for name in loaded.files}
            loaded.close()
            return manifest, arrays
        except Exception:
            return {}, {}

    def _write(self, entries, arrays):
        self.model_dir.mkdir(parents=True, exist_ok=True)
        tmp_arrays = self.arrays_path.with_suffix(".tmp.npz")
        np.savez_compressed(str(tmp_arrays), **arrays)
        tmp_arrays.replace(self.arrays_path)
        manifest = {
            "schema_version": 1,
            "backend": "jetson_trt",
            "engine": str(self.engine_path),
            "engine_sha256": self.engine_key,
            "entries": entries,
            "updated_at": time.time(),
        }
        tmp_manifest = self.manifest_path.with_suffix(".tmp.json")
        tmp_manifest.write_text(json.dumps(manifest, indent=2, sort_keys=True))
        tmp_manifest.replace(self.manifest_path)


def load_grayscale_image(path, target_size=None):
    path = Path(path).expanduser()
    if path.suffix.lower() == ".pgm":
        image = _read_p5_pgm(path)
    else:
        try:
            from PIL import Image
        except ImportError as exc:
            raise JetsonTrtExecutionError("Pillow is required to read non-PGM images") from exc
        image = np.array(Image.open(str(path)).convert("L"), dtype=np.uint8)
    if target_size and image.shape != target_size:
        image = _resize_grayscale(image, target_size)
    return image


def _read_p5_pgm(path):
    data = Path(path).read_bytes()
    index = 0

    def read_token():
        nonlocal index
        while index < len(data):
            if data[index] in b" \t\r\n":
                index += 1
                continue
            if data[index] == 35:
                while index < len(data) and data[index] not in b"\r\n":
                    index += 1
                continue
            break
        start = index
        while index < len(data) and data[index] not in b" \t\r\n":
            index += 1
        if start == index:
            raise ValueError("missing PGM token")
        return data[start:index].decode("ascii")

    magic = read_token()
    if magic != "P5":
        raise ValueError("unsupported PGM magic: {}".format(magic))
    width = int(read_token())
    height = int(read_token())
    maxval = int(read_token())
    if maxval > 255:
        raise ValueError("16-bit PGM is not supported")
    if index < len(data) and data[index] in b" \t\r\n":
        index += 1
    pixels = data[index:]
    expected = width * height
    if len(pixels) != expected:
        raise ValueError("expected {} PGM pixels, got {}".format(expected, len(pixels)))
    return np.frombuffer(pixels, dtype=np.uint8).reshape((height, width)).copy()


def _resize_grayscale(image, target_size):
    target_h, target_w = target_size
    try:
        from PIL import Image

        pil = Image.fromarray(image, mode="L")
        pil = pil.resize((target_w, target_h), Image.BILINEAR)
        return np.array(pil, dtype=np.uint8)
    except ImportError:
        y_idx = np.linspace(0, image.shape[0] - 1, target_h).astype(np.int64)
        x_idx = np.linspace(0, image.shape[1] - 1, target_w).astype(np.int64)
        return image[y_idx][:, x_idx].astype(np.uint8)


def _backend_image_size(backend):
    info = backend.get_info()
    for binding in info.get("bindings", []):
        if not binding.get("is_input"):
            continue
        shape = list(binding.get("shape") or [])
        if len(shape) == 4:
            if shape[1] in (1, 3):
                return int(shape[2]), int(shape[3])
            return int(shape[1]), int(shape[2])
    return 299, 299


def enrollment_cache_key(enrollment, sample_path):
    stat = sample_path.stat()
    return {
        "id": enrollment.id,
        "subject_id": enrollment.subject_id,
        "finger_id": enrollment.finger_id,
        "sample_path": str(sample_path.resolve()),
        "size": int(stat.st_size),
        "mtime_ns": int(stat.st_mtime_ns),
    }


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_stem(value):
    safe = []
    for char in value:
        if char.isalnum() or char in ("-", "_", "."):
            safe.append(char)
        else:
            safe.append("_")
    return "".join(safe).strip("._") or "model"
