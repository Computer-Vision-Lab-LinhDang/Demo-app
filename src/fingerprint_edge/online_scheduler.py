"""Online scheduler for sensor-to-compute fingerprint jobs."""

from typing import List, Tuple

from .online_protocol import (
    DataRoute,
    JobSpec,
    NodeRegistration,
    ROLE_COMPUTE,
    ScheduleDecision,
    TRANSPORT_LAN,
    TRANSPORT_RELAY,
    TRANSPORT_TAILSCALE,
)
from .online_registry import OnlineRegistry


class SchedulingError(RuntimeError):
    pass


class OnlineScheduler:
    def __init__(self, registry: OnlineRegistry):
        self.registry = registry

    def schedule(self, job: JobSpec) -> ScheduleDecision:
        sensor_node = self.registry.require_node(job.sensor_node_id)
        candidates = self.registry.compute_nodes(model_id=job.model_id)
        if not candidates:
            raise SchedulingError("no compute node supports model {}".format(job.model_id))

        ranked = sorted(
            (self._score_candidate(job, sensor_node, compute_node) for compute_node in candidates),
            key=lambda item: item[0],
        )
        score, compute_node, route, reasons = ranked[0]
        return ScheduleDecision(
            job_id=job.job_id,
            compute_node_id=compute_node.node_id,
            route=route,
            estimated_latency_seconds=self._estimate_latency(score, route),
            reasons=reasons,
        )

    def _score_candidate(
        self,
        job: JobSpec,
        sensor_node: NodeRegistration,
        compute_node: NodeRegistration,
    ) -> Tuple[float, NodeRegistration, DataRoute, List[str]]:
        reasons: List[str] = []
        score = 100.0

        if compute_node.node_id == sensor_node.node_id and compute_node.has_role(ROLE_COMPUTE):
            transport = TRANSPORT_LAN
            direct = True
            score = 0.0
            reasons.append("same_node")
        elif same_lan(sensor_node, compute_node):
            transport = TRANSPORT_LAN
            direct = True
            score = 10.0
            reasons.append("same_lan")
        elif sensor_node.network.tailscale_ip and compute_node.network.tailscale_ip:
            transport = TRANSPORT_TAILSCALE
            direct = True
            score = 25.0
            reasons.append("tailscale_direct")
        else:
            transport = TRANSPORT_RELAY
            direct = False
            score = 60.0
            reasons.append("server_relay_fallback")

        compute = compute_node.compute
        if compute is None:
            score += 1000.0
            reasons.append("missing_compute_capability")
        else:
            if compute.full_gallery:
                reasons.append("full_gallery_local")
            else:
                score += 40.0
                reasons.append("gallery_not_local")
            score += compute.queue_depth * 15.0
            if compute.queue_depth:
                reasons.append("queue_depth_{}".format(compute.queue_depth))

        upload_url = upload_url_for_route(sensor_node, compute_node, transport)
        route = DataRoute(
            transport=transport,
            source_node_id=sensor_node.node_id,
            compute_node_id=compute_node.node_id,
            upload_url=upload_url,
            direct=direct,
            reason=",".join(reasons),
        )
        return score, compute_node, route, reasons

    def _estimate_latency(self, score: float, route: DataRoute) -> float:
        if route.transport == TRANSPORT_LAN:
            base = 2.0 if route.source_node_id == route.compute_node_id else 2.6
        elif route.transport == TRANSPORT_TAILSCALE:
            base = 3.4
        else:
            base = 4.5
        return min(base + score / 100.0, 5.0)


def same_lan(left: NodeRegistration, right: NodeRegistration) -> bool:
    left_prefix = lan_prefix(left.network.lan_ip)
    right_prefix = lan_prefix(right.network.lan_ip)
    return bool(left_prefix and right_prefix and left_prefix == right_prefix)


def lan_prefix(ip: str) -> str:
    parts = (ip or "").split(".")
    if len(parts) != 4:
        return ""
    return ".".join(parts[:3])


def upload_url_for_route(sensor_node: NodeRegistration, compute_node: NodeRegistration, transport: str) -> str:
    if transport == TRANSPORT_RELAY:
        return "/api/v1/jobs/probe-upload"
    host = compute_node.network.preferred_data_host(transport)
    if not host:
        return "/api/v1/jobs/probe-upload"
    return "http://{}:7702/api/v1/probes".format(host)
