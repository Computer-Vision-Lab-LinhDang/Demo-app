class UiState:
    def __init__(self):
        self.status = None
        self.sensor_probe = None
        self.last_capture = None
        self.last_error = ""

    def health_status(self):
        if not self.status:
            return "unknown"
        return self.status.get("health", {}).get("status", "unknown")

    def mode(self):
        if not self.status:
            return "offline_standalone"
        return self.status.get("mode", "offline_standalone")

    def sensor_ready(self):
        source = self.sensor_probe or (self.status or {}).get("sensor") or {}
        return bool(source.get("ready_for_capture"))

    def device_id(self):
        if not self.status:
            return "-"
        return self.status.get("device_id", "-")
