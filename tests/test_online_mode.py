import unittest

from fingerprint_edge.cli import _online_qc_payload
from fingerprint_edge.online_deploy import build_deploy_plan
from fingerprint_edge.online_dvc import DvcLayout, DvcRemoteConfig, GallerySyncPlan
from fingerprint_edge.online_protocol import (
    ComputeCapability,
    DriverPackage,
    JobSpec,
    ModelVersion,
    NetworkAddress,
    NodeRegistration,
    ROLE_COMPUTE,
    ROLE_SENSOR,
    SensorCapability,
    Topic,
    TRANSPORT_LAN,
    TRANSPORT_RELAY,
)
from fingerprint_edge.online_registry import OnlineRegistry
from fingerprint_edge.online_scheduler import OnlineScheduler, SchedulingError


class OnlineModeTest(unittest.TestCase):
    def test_qc_payload_passes_reference_topology(self):
        payload = _online_qc_payload(include_sample=True)

        self.assertTrue(payload["ok"])
        self.assertEqual(payload["decision"]["compute_node_id"], "jetson-c")
        self.assertEqual(payload["decision"]["route"]["transport"], TRANSPORT_LAN)
        self.assertEqual(len(payload["sample_registry"]["nodes"]), 3)

    def test_scheduler_prefers_same_node_before_lan(self):
        registry = OnlineRegistry()
        registry.upsert_model(
            ModelVersion(
                model_id="model-a",
                name="Model A",
                family="FLARE",
                backend="tensorrt",
                dvc_path="models/flare/model-a",
                active=True,
            )
        )
        registry.register_node(
            NodeRegistration(
                node_id="jetson-a",
                hostname="jetson-a",
                roles=[ROLE_SENSOR, ROLE_COMPUTE],
                network=NetworkAddress(lan_ip="10.0.0.11"),
                sensors=[SensorCapability(sensor_id="sensor-a", sensor_type="ibscan", driver_id="driver-a")],
                compute=ComputeCapability(model_ids=["model-a"], full_gallery=True),
            )
        )
        registry.register_node(
            NodeRegistration(
                node_id="jetson-b",
                hostname="jetson-b",
                roles=[ROLE_COMPUTE],
                network=NetworkAddress(lan_ip="10.0.0.12"),
                compute=ComputeCapability(model_ids=["model-a"], full_gallery=True),
            )
        )

        decision = OnlineScheduler(registry).schedule(
            JobSpec(
                job_id="job-a",
                job_type="identify",
                sensor_node_id="jetson-a",
                sensor_id="sensor-a",
                model_id="model-a",
            )
        )

        self.assertEqual(decision.compute_node_id, "jetson-a")
        self.assertEqual(decision.route.transport, TRANSPORT_LAN)
        self.assertIn("same_node", decision.reasons)

    def test_scheduler_falls_back_to_relay_when_no_direct_network(self):
        registry = OnlineRegistry()
        registry.register_node(
            NodeRegistration(
                node_id="sensor-pc",
                hostname="sensor-pc",
                roles=[ROLE_SENSOR],
                network=NetworkAddress(lan_ip="10.1.0.20"),
                sensors=[SensorCapability(sensor_id="sensor-a", sensor_type="ibscan", driver_id="driver-a")],
            )
        )
        registry.register_node(
            NodeRegistration(
                node_id="jetson-c",
                hostname="jetson-c",
                roles=[ROLE_COMPUTE],
                network=NetworkAddress(lan_ip="172.16.0.12"),
                compute=ComputeCapability(model_ids=["model-a"], full_gallery=True),
            )
        )

        decision = OnlineScheduler(registry).schedule(
            JobSpec(
                job_id="job-a",
                job_type="identify",
                sensor_node_id="sensor-pc",
                sensor_id="sensor-a",
                model_id="model-a",
            )
        )

        self.assertEqual(decision.route.transport, TRANSPORT_RELAY)
        self.assertFalse(decision.route.direct)
        self.assertEqual(decision.route.upload_url, "/api/v1/jobs/probe-upload")

    def test_scheduler_rejects_missing_model_support(self):
        registry = OnlineRegistry()
        registry.register_node(NodeRegistration(node_id="sensor", hostname="sensor", roles=[ROLE_SENSOR]))
        registry.register_node(
            NodeRegistration(
                node_id="compute",
                hostname="compute",
                roles=[ROLE_COMPUTE],
                compute=ComputeCapability(model_ids=["other-model"]),
            )
        )

        with self.assertRaises(SchedulingError):
            OnlineScheduler(registry).schedule(
                JobSpec(
                    job_id="job-a",
                    job_type="identify",
                    sensor_node_id="sensor",
                    sensor_id="sensor-a",
                    model_id="model-a",
                )
            )

    def test_registry_resolves_driver_by_sensor_os_and_arch(self):
        registry = OnlineRegistry()
        registry.upsert_driver(
            DriverPackage(
                driver_id="ibscan-arm",
                sensor_type="ibscan",
                version="4.3.0",
                os="ubuntu",
                arch="aarch64",
                docker_image="fingerprint/ibscan-agent:arm64",
                package_uri="s3://fingerprint-dvc/drivers/ibscan/arm64.zip",
            )
        )

        self.assertEqual(registry.driver_for_sensor("ibscan", "ubuntu", "aarch64").driver_id, "ibscan-arm")
        self.assertIsNone(registry.driver_for_sensor("ibscan", "ubuntu", "x86_64"))

    def test_dvc_and_deploy_contracts(self):
        layout = DvcLayout()
        remote = DvcRemoteConfig(endpoint_url="http://minio:9000")
        sync = GallerySyncPlan(
            model_id="model-a",
            gallery_version="v1",
            dvc_paths=[layout.model_path("flare", "v1"), layout.full_gallery_path("v1")],
        )
        model = ModelVersion(
            model_id="model-a",
            name="Model A",
            family="FLARE",
            backend="tensorrt",
            dvc_path=layout.model_path("flare", "v1"),
        )
        node = NodeRegistration(node_id="jetson-a", hostname="jetson-a")

        deploy = build_deploy_plan(
            deployment_id="deploy-a",
            node=node,
            docker_image="fingerprint/edge-agent:test",
            models=[model],
            drivers=[],
            dvc_paths=sync.dvc_paths,
        )

        self.assertIn("endpointurl http://minio:9000", "\n".join(remote.dvc_commands()))
        self.assertEqual(sync.pull_commands(), ["dvc pull models/flare/v1", "dvc pull gallery/full/v1"])
        self.assertTrue(deploy.rollback_on_failure)
        self.assertIn("identify-smoke", deploy.smoke_tests)

    def test_topic_rendering(self):
        self.assertEqual(Topic.render(Topic.NODE_COMMANDS, node_id="jetson-a"), "nodes/jetson-a/commands")


if __name__ == "__main__":
    unittest.main()
