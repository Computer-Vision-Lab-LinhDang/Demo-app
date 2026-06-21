"""Online-mode protocol contracts.

This module is intentionally dependency-light. The server, MQTT bridge, and
edge agent can share these dataclasses without importing FastAPI, paho-mqtt, or
WebRTC libraries.
"""

import json
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


ROLE_SENSOR = "sensor"
ROLE_COMPUTE = "compute"
ROLE_OFFLINE_UI = "offline_ui"

TRANSPORT_LAN = "lan"
TRANSPORT_TAILSCALE = "tailscale"
TRANSPORT_RELAY = "server_relay"

JOB_IDENTIFY = "identify"
JOB_VERIFY = "verify"
JOB_PAD = "pad"
JOB_ENROLL = "enroll"


class Topic:
    """MQTT topic templates used by the online control plane."""

    NODE_REGISTER = "nodes/{node_id}/register"
    NODE_HEARTBEAT = "nodes/{node_id}/heartbeat"
    NODE_STATUS = "nodes/{node_id}/status"
    NODE_CAPABILITIES = "nodes/{node_id}/capabilities"
    NODE_COMMANDS = "nodes/{node_id}/commands"
    NODE_ACKS = "nodes/{node_id}/acks"
    SENSOR_STATUS = "sensors/{node_id}/{sensor_id}/status"
    SENSOR_PREVIEW_CONTROL = "sensors/{node_id}/{sensor_id}/preview/control"
    SENSOR_PREVIEW_META = "sensors/{node_id}/{sensor_id}/preview/meta"
    JOB_REQUEST = "jobs/{job_id}/request"
    JOB_STATE = "jobs/{job_id}/state"
    JOB_RESULT = "jobs/{job_id}/result"
    DEPLOY_COMMAND = "deploy/{node_id}/command"
    DEPLOY_STATE = "deploy/{node_id}/state"

    @staticmethod
    def render(template: str, **values: str) -> str:
        return template.format(**values)


@dataclass
class NetworkAddress:
    lan_ip: str = ""
    tailscale_ip: str = ""
    control_url: str = ""
    preview_url: str = ""
    artifact_url: str = ""

    def preferred_data_host(self, transport: str) -> str:
        if transport == TRANSPORT_LAN and self.lan_ip:
            return self.lan_ip
        if transport == TRANSPORT_TAILSCALE and self.tailscale_ip:
            return self.tailscale_ip
        return self.lan_ip or self.tailscale_ip


@dataclass
class SensorCapability:
    sensor_id: str
    sensor_type: str
    driver_id: str
    product_id: str = ""
    vendor_id: str = ""
    preview_fps: int = 15
    max_width: int = 1600
    max_height: int = 1000
    status: str = "unknown"


@dataclass
class ComputeCapability:
    gpu: bool = False
    tensorrt: bool = False
    cuda: str = ""
    arch: str = ""
    max_concurrent_jobs: int = 1
    active_jobs: int = 0
    full_gallery: bool = True
    active_model_id: str = ""
    model_ids: List[str] = field(default_factory=list)

    @property
    def queue_depth(self) -> int:
        return max(int(self.active_jobs), 0)


@dataclass
class NodeRegistration:
    node_id: str
    hostname: str
    os: str = "ubuntu"
    roles: List[str] = field(default_factory=list)
    network: NetworkAddress = field(default_factory=NetworkAddress)
    sensors: List[SensorCapability] = field(default_factory=list)
    compute: Optional[ComputeCapability] = None
    agent_version: str = "0.1.0"
    last_seen_at: float = field(default_factory=time.time)

    def has_role(self, role: str) -> bool:
        return role in set(self.roles)

    def sensor(self, sensor_id: str) -> Optional[SensorCapability]:
        for sensor in self.sensors:
            if sensor.sensor_id == sensor_id:
                return sensor
        return None

    def supports_model(self, model_id: str) -> bool:
        if not self.compute:
            return False
        return not model_id or model_id in set(self.compute.model_ids)


@dataclass
class DriverPackage:
    driver_id: str
    sensor_type: str
    version: str
    os: str
    arch: str
    docker_image: str
    package_uri: str
    udev_rules: List[str] = field(default_factory=list)
    required_devices: List[str] = field(default_factory=list)
    smoke_test_command: List[str] = field(default_factory=list)


@dataclass
class ModelVersion:
    model_id: str
    name: str
    family: str
    backend: str
    dvc_path: str
    artifact_uri: str = ""
    engine_path: str = ""
    preprocess_profile: str = "auto_enhance_align_v1"
    precision: str = "fp16"
    embedding_dim: int = 256
    sha256: str = ""
    active: bool = False


@dataclass
class DvcShard:
    shard_id: str
    dvc_path: str
    assignment: str = "full_gallery"
    sample_count: int = 0
    template_count: int = 0
    version: str = ""


@dataclass
class JobSpec:
    job_id: str
    job_type: str
    sensor_node_id: str
    sensor_id: str
    model_id: str
    subject_id: str = ""
    finger_id: str = ""
    top_k: int = 5
    max_latency_seconds: float = 5.0
    allow_raw_transfer: bool = True
    created_at: float = field(default_factory=time.time)


@dataclass
class DataRoute:
    transport: str
    source_node_id: str
    compute_node_id: str
    upload_url: str
    direct: bool
    reason: str


@dataclass
class ScheduleDecision:
    job_id: str
    compute_node_id: str
    route: DataRoute
    estimated_latency_seconds: float
    reasons: List[str] = field(default_factory=list)


@dataclass
class PreviewSession:
    session_id: str
    node_id: str
    sensor_id: str
    transport: str
    stream_url: str
    fps: int
    codec: str = "webrtc"
    created_at: float = field(default_factory=time.time)


@dataclass
class DeployPlan:
    deployment_id: str
    node_id: str
    docker_image: str
    model_ids: List[str]
    driver_ids: List[str]
    dvc_paths: List[str]
    env_keys: List[str] = field(default_factory=list)
    smoke_tests: List[str] = field(default_factory=list)
    rollback_on_failure: bool = True


def to_dict(value: Any) -> Dict[str, Any]:
    if hasattr(value, "__dataclass_fields__"):
        return asdict(value)
    if isinstance(value, dict):
        return value
    raise TypeError("unsupported protocol value: {}".format(type(value).__name__))


def to_json(value: Any) -> str:
    return json.dumps(to_dict(value), indent=2, sort_keys=True)


def require_fields(payload: Dict[str, Any], fields: List[str]) -> None:
    missing = [field for field in fields if payload.get(field) in (None, "")]
    if missing:
        raise ValueError("missing required fields: {}".format(", ".join(missing)))


def qos_for_topic(topic: str) -> int:
    if "/heartbeat" in topic or "/preview/meta" in topic:
        return 0
    return 1
