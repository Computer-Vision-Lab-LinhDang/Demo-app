"""Deployment plan builder for online edge nodes."""

from typing import List

from .online_protocol import DeployPlan, DriverPackage, ModelVersion, NodeRegistration


def build_deploy_plan(
    deployment_id: str,
    node: NodeRegistration,
    docker_image: str,
    models: List[ModelVersion],
    drivers: List[DriverPackage],
    dvc_paths: List[str],
    env_keys: List[str] = None,
) -> DeployPlan:
    smoke_tests = [
        "agent-health",
        "driver-probe" if drivers else "skip-driver-probe",
        "model-load" if models else "skip-model-load",
        "identify-smoke" if models else "skip-identify-smoke",
    ]
    return DeployPlan(
        deployment_id=deployment_id,
        node_id=node.node_id,
        docker_image=docker_image,
        model_ids=[model.model_id for model in models],
        driver_ids=[driver.driver_id for driver in drivers],
        dvc_paths=list(dvc_paths),
        env_keys=list(env_keys or []),
        smoke_tests=smoke_tests,
        rollback_on_failure=True,
    )
