import json
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from socketserver import ThreadingMixIn

from .edge_store import EdgeStore
from .flare_runner import to_pretty_json
from .jetson_trt_runner import JetsonTrtExecutionError, JetsonTrtRunner


class ThreadingHTTPServerCompat(ThreadingMixIn, HTTPServer):
    daemon_threads = True


class JetsonTrtService:
    def __init__(self):
        self.runners = {}

    def match(self, payload):
        state_dir = Path(required(payload, "state_dir")).expanduser()
        probe_image = Path(required(payload, "probe_image")).expanduser()
        engine = Path(required(payload, "engine")).expanduser()
        worker_root = Path(required(payload, "worker_root")).expanduser()
        top_k = int(payload.get("top_k") or 5)
        subject_id = payload.get("subject_id") or None
        finger_id = payload.get("finger_id") or None

        store = EdgeStore(state_dir)
        gallery = store.list_enrollments(subject_id=subject_id, finger_id=finger_id)
        runner = self._runner(worker_root, engine)
        result = runner.match(
            probe_image=probe_image,
            gallery=gallery,
            top_k=top_k,
            cache_dir=state_dir / "embedding_cache",
            use_cache=not bool(payload.get("no_cache")),
        )
        result["service"] = {
            "mode": "resident",
            "subject_id": subject_id,
            "finger_id": finger_id,
        }
        return result

    def _runner(self, worker_root, engine):
        key = (str(worker_root.expanduser().resolve()), str(engine.expanduser().resolve()))
        runner = self.runners.get(key)
        if runner is None:
            runner = JetsonTrtRunner(worker_root=worker_root, engine_path=engine)
            self.runners[key] = runner
        return runner


def run_service(host, port):
    service = JetsonTrtService()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/health":
                self._send_json({"ok": True, "service": "jetson_trt", "time": time.time()})
            else:
                self.send_error(404)

        def do_POST(self):
            if self.path != "/match":
                self.send_error(404)
                return
            try:
                payload = self._read_json()
                self._send_json(service.match(payload))
            except JetsonTrtExecutionError as exc:
                self._send_json(exc.as_dict(), status=500)
            except Exception as exc:
                self._send_json({"ok": False, "error": "{}: {}".format(type(exc).__name__, exc)}, status=500)

        def log_message(self, fmt, *args):
            return

        def _read_json(self):
            length = int(self.headers.get("Content-Length") or "0")
            raw = self.rfile.read(length)
            if not raw:
                return {}
            return json.loads(raw.decode("utf-8"))

        def _send_json(self, payload, status=200):
            body = to_pretty_json(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServerCompat((host, int(port)), Handler)
    print(to_pretty_json({"ok": True, "service": "jetson_trt", "host": host, "port": int(port)}), flush=True)
    server.serve_forever()


def required(payload, key):
    value = payload.get(key)
    if value is None or value == "":
        raise ValueError("missing required field: {}".format(key))
    return value
