"""In-memory registry primitives for online mode.

The production server will persist these records in Postgres. The in-memory
registry keeps scheduler and protocol behavior testable without a database.
"""

import time
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional

from .online_protocol import (
    ComputeCapability,
    DriverPackage,
    DvcShard,
    ModelVersion,
    NodeRegistration,
    ROLE_COMPUTE,
    ROLE_SENSOR,
)


@dataclass
class OnlineRegistry:
    nodes: Dict[str, NodeRegistration] = field(default_factory=dict)
    drivers: Dict[str, DriverPackage] = field(default_factory=dict)
    models: Dict[str, ModelVersion] = field(default_factory=dict)
    shards: Dict[str, DvcShard] = field(default_factory=dict)

    def register_node(self, node: NodeRegistration) -> NodeRegistration:
        node.last_seen_at = time.time()
        self.nodes[node.node_id] = node
        return node

    def heartbeat(self, node_id: str) -> NodeRegistration:
        node = self.require_node(node_id)
        node.last_seen_at = time.time()
        return node

    def require_node(self, node_id: str) -> NodeRegistration:
        node = self.nodes.get(node_id)
        if node is None:
            raise KeyError("node is not registered: {}".format(node_id))
        return node

    def sensor_nodes(self) -> List[NodeRegistration]:
        return [node for node in self.nodes.values() if node.has_role(ROLE_SENSOR)]

    def compute_nodes(self, model_id: str = "") -> List[NodeRegistration]:
        nodes = []
        for node in self.nodes.values():
            if not node.has_role(ROLE_COMPUTE) or node.compute is None:
                continue
            if model_id and not node.supports_model(model_id):
                continue
            nodes.append(node)
        return nodes

    def upsert_driver(self, driver: DriverPackage) -> DriverPackage:
        self.drivers[driver.driver_id] = driver
        return driver

    def driver_for_sensor(self, sensor_type: str, os_name: str, arch: str) -> Optional[DriverPackage]:
        candidates = [
            driver
            for driver in self.drivers.values()
            if driver.sensor_type == sensor_type and driver.os == os_name and driver.arch == arch
        ]
        candidates.sort(key=lambda item: item.version, reverse=True)
        return candidates[0] if candidates else None

    def upsert_model(self, model: ModelVersion) -> ModelVersion:
        if model.active:
            for existing in self.models.values():
                if existing.family == model.family and existing.backend == model.backend:
                    existing.active = False
        self.models[model.model_id] = model
        return model

    def active_model(self, family: str = "", backend: str = "") -> Optional[ModelVersion]:
        for model in self.models.values():
            if not model.active:
                continue
            if family and model.family != family:
                continue
            if backend and model.backend != backend:
                continue
            return model
        return None

    def upsert_shard(self, shard: DvcShard) -> DvcShard:
        self.shards[shard.shard_id] = shard
        return shard

    def full_gallery_shards(self) -> List[DvcShard]:
        return [shard for shard in self.shards.values() if shard.assignment == "full_gallery"]


def node_with_compute(
    node_id: str,
    lan_ip: str,
    tailscale_ip: str,
    model_ids: Iterable[str],
    queue_depth: int = 0,
) -> NodeRegistration:
    from .online_protocol import NetworkAddress

    return NodeRegistration(
        node_id=node_id,
        hostname=node_id,
        roles=[ROLE_COMPUTE],
        network=NetworkAddress(lan_ip=lan_ip, tailscale_ip=tailscale_ip),
        compute=ComputeCapability(
            gpu=True,
            tensorrt=True,
            max_concurrent_jobs=1,
            active_jobs=queue_depth,
            full_gallery=True,
            model_ids=list(model_ids),
        ),
    )
