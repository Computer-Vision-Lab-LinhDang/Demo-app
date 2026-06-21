import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any, List

from .edge_store import EdgeStore, enrollments_as_dicts
from .edge_status import collect_edge_status
from .flare_runner import FlareExecutionError, FlareRunner, to_pretty_json
from .ibscan_capture import capture_ibscan
from .ibscan_monitor import monitor_ibscan_preview
from .model_artifact import list_artifacts, refresh_manifest, validate_artifact
from .pairs import find_pair
from .sensor_probe import probe_sensor
from .trt_benchmark import DEFAULT_TRTEXEC, benchmark_artifact_engines


def main(argv=None):
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except FlareExecutionError as exc:
        print(to_pretty_json(exc.as_dict()), file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


def _build_parser():
    parser = argparse.ArgumentParser(
        prog="fingerprint-edge",
        description="MVP edge runtime for raw fingerprint registration and FLARE matching.",
    )
    sub = parser.add_subparsers(dest="command")
    sub.required = True

    init_cmd = sub.add_parser("init", help="Initialize a local edge state directory.")
    init_cmd.add_argument("--state-dir", required=True, type=Path)
    init_cmd.set_defaults(func=_cmd_init)

    register_cmd = sub.add_parser("register", help="Register one raw gallery sample.")
    register_cmd.add_argument("--state-dir", required=True, type=Path)
    register_cmd.add_argument("--image", required=True, type=Path)
    register_cmd.add_argument("--subject-id", required=True)
    register_cmd.add_argument("--finger-id", required=True)
    register_cmd.add_argument("--sample-id")
    register_cmd.add_argument("--capture-mode", default="mock_file")
    register_cmd.add_argument("--link-raw", action="store_true", help="Symlink raw image instead of copying it.")
    register_cmd.set_defaults(func=_cmd_register)

    list_cmd = sub.add_parser("list-enrollments", help="List local raw enrollments.")
    list_cmd.add_argument("--state-dir", required=True, type=Path)
    list_cmd.add_argument("--subject-id")
    list_cmd.add_argument("--finger-id")
    list_cmd.set_defaults(func=_cmd_list)

    match_cmd = sub.add_parser("match", help="Run FLARE matching against local enrollments.")
    _add_match_args(match_cmd)
    match_cmd.add_argument("--probe-image", required=True, type=Path)
    match_cmd.add_argument("--subject-id", help="Restrict gallery to one subject.")
    match_cmd.add_argument("--finger-id", help="Restrict gallery to one finger.")
    match_cmd.set_defaults(func=_cmd_match)

    jetson_trt_cmd = sub.add_parser("jetson-trt-match", help="Run Jetson TensorRT matching against local enrollments.")
    jetson_trt_cmd.add_argument("--state-dir", required=True, type=Path)
    jetson_trt_cmd.add_argument("--probe-image", required=True, type=Path)
    jetson_trt_cmd.add_argument("--engine", required=True, type=Path)
    jetson_trt_cmd.add_argument("--worker-root", required=True, type=Path)
    jetson_trt_cmd.add_argument("--top-k", default=5, type=int)
    jetson_trt_cmd.add_argument("--subject-id", help="Restrict gallery to one subject.")
    jetson_trt_cmd.add_argument("--finger-id", help="Restrict gallery to one finger.")
    jetson_trt_cmd.add_argument("--no-cache", action="store_true", help="Disable gallery embedding cache.")
    jetson_trt_cmd.set_defaults(func=_cmd_jetson_trt_match)

    jetson_trt_service_cmd = sub.add_parser("jetson-trt-service", help="Run resident Jetson TensorRT match service.")
    jetson_trt_service_cmd.add_argument("--host", default="127.0.0.1")
    jetson_trt_service_cmd.add_argument("--port", default=8765, type=int)
    jetson_trt_service_cmd.set_defaults(func=_cmd_jetson_trt_service)

    pair_cmd = sub.add_parser("find-pair", help="Find a local same-ID pair for mock testing.")
    pair_cmd.add_argument("--nist-root", required=True, type=Path)
    pair_cmd.add_argument("--manifest", type=Path)
    pair_cmd.add_argument("--preferred-subject", default="00002313")
    pair_cmd.add_argument("--preferred-finger", default="10")
    pair_cmd.set_defaults(func=_cmd_find_pair)

    demo_cmd = sub.add_parser("demo-pair", help="Register a local pair and run FLARE matching.")
    _add_match_args(demo_cmd)
    demo_cmd.add_argument("--nist-root", required=True, type=Path)
    demo_cmd.add_argument("--manifest", type=Path)
    demo_cmd.add_argument("--preferred-subject", default="00002313")
    demo_cmd.add_argument("--preferred-finger", default="10")
    demo_cmd.add_argument("--reset-state", action="store_true")
    demo_cmd.set_defaults(func=_cmd_demo_pair)

    sensor_cmd = sub.add_parser("sensor-probe", help="Probe USB sensor and IBScan runtime readiness.")
    sensor_cmd.set_defaults(func=_cmd_sensor_probe)

    preview_cmd = sub.add_parser("sensor-preview-monitor", help="Monitor IBScan preview frames without registering.")
    preview_cmd.add_argument("--driver-root", type=Path, help="Root containing mdgt_edge/sensor/ibscan_driver.py.")
    preview_cmd.add_argument("--lib-path", help="Explicit libIBScanUltimate.so path.")
    preview_cmd.add_argument("--nfiq2-lib-path", help="Explicit libIBScanNFIQ2.so path.")
    preview_cmd.add_argument("--duration", type=float, default=10.0)
    preview_cmd.add_argument("--sample-interval", type=float, default=1.0)
    preview_cmd.add_argument("--output-image", type=Path, help="Save the latest preview frame for diagnostics.")
    preview_cmd.set_defaults(func=_cmd_sensor_preview_monitor)

    capture_cmd = sub.add_parser("sensor-capture", help="Capture one image from an IBScan sensor.")
    capture_cmd.add_argument("--driver-root", type=Path, help="Root containing mdgt_edge/sensor/ibscan_driver.py.")
    capture_cmd.add_argument("--lib-path", help="Explicit libIBScanUltimate.so path.")
    capture_cmd.add_argument("--nfiq2-lib-path", help="Explicit libIBScanNFIQ2.so path.")
    capture_cmd.add_argument("--mode", choices=("verify", "enroll"), default="verify")
    capture_cmd.add_argument("--capture-duration", type=float, default=4.0)
    capture_cmd.add_argument(
        "--wait-for-finger-timeout",
        type=float,
        default=0.0,
        help="Wait this many seconds for a nonblank/finger preview before taking the capture.",
    )
    capture_cmd.add_argument("--output-image", type=Path)
    capture_cmd.add_argument("--output-dir", type=Path)
    capture_cmd.add_argument(
        "--debug-preview-image",
        type=Path,
        help="Save the latest preview frame even when capture does not produce a valid enrollment image.",
    )
    capture_cmd.add_argument("--state-dir", type=Path)
    capture_cmd.add_argument("--subject-id")
    capture_cmd.add_argument("--finger-id")
    capture_cmd.add_argument("--sample-id")
    capture_cmd.set_defaults(func=_cmd_sensor_capture)

    artifact_refresh = sub.add_parser("artifact-refresh", help="Refresh model artifact manifest hashes.")
    artifact_refresh.add_argument("--artifact-dir", required=True, type=Path)
    artifact_refresh.add_argument("--manifest", default="model_manifest.json")
    artifact_refresh.add_argument("--model-family", default="FLARE")
    artifact_refresh.add_argument("--runtime", default="onnx+tensorrt")
    artifact_refresh.set_defaults(func=_cmd_artifact_refresh)

    artifact_list = sub.add_parser("artifact-list", help="List model artifact manifest contents.")
    artifact_list.add_argument("--artifact-dir", required=True, type=Path)
    artifact_list.add_argument("--manifest", default="model_manifest.json")
    artifact_list.set_defaults(func=_cmd_artifact_list)

    artifact_validate = sub.add_parser("artifact-validate", help="Validate model artifact hashes.")
    artifact_validate.add_argument("--artifact-dir", required=True, type=Path)
    artifact_validate.add_argument("--manifest", default="model_manifest.json")
    artifact_validate.set_defaults(func=_cmd_artifact_validate)

    artifact_benchmark = sub.add_parser("artifact-benchmark", help="Benchmark TensorRT engines with trtexec.")
    artifact_benchmark.add_argument("--artifact-dir", required=True, type=Path)
    artifact_benchmark.add_argument("--manifest", default="model_manifest.json")
    artifact_benchmark.add_argument("--trtexec", default=DEFAULT_TRTEXEC)
    artifact_benchmark.add_argument("--duration-seconds", default=1, type=float)
    artifact_benchmark.add_argument("--warm-up-ms", default=100, type=int)
    artifact_benchmark.add_argument("--iterations", default=3, type=int)
    artifact_benchmark.add_argument("--timeout-seconds", default=120, type=int)
    artifact_benchmark.add_argument(
        "--engine",
        action="append",
        dest="engines",
        help="Engine relative path or file name to benchmark. Repeat for multiple engines.",
    )
    artifact_benchmark.set_defaults(func=_cmd_artifact_benchmark)

    status_cmd = sub.add_parser("edge-status", help="Collect Jetson edge heartbeat/status JSON.")
    status_cmd.add_argument("--device-id")
    status_cmd.add_argument("--mode", default="online_managed")
    status_cmd.add_argument("--state-dir", type=Path)
    status_cmd.add_argument("--artifact-dir", type=Path)
    status_cmd.add_argument("--manifest", default="model_manifest.json")
    status_cmd.add_argument("--flare-root", type=Path)
    status_cmd.add_argument("--flare-python", type=Path)
    status_cmd.add_argument("--trtexec", default=DEFAULT_TRTEXEC)
    status_cmd.add_argument("--benchmark-artifacts", action="store_true")
    status_cmd.add_argument("--skip-sensor", action="store_true")
    status_cmd.set_defaults(func=_cmd_edge_status)

    online_sample_cmd = sub.add_parser(
        "online-sample-plan",
        help="Print the reference online-mode topology, scheduler, DVC, and deploy plan.",
    )
    online_sample_cmd.set_defaults(func=_cmd_online_sample_plan)

    online_qc_cmd = sub.add_parser("online-qc", help="Run dependency-light QC checks for online-mode contracts.")
    online_qc_cmd.set_defaults(func=_cmd_online_qc)

    return parser


def _add_match_args(parser):
    parser.add_argument("--state-dir", required=True, type=Path)
    parser.add_argument("--flare-root", required=True, type=Path)
    parser.add_argument("--work-dir", type=Path)
    parser.add_argument("--python", default=sys.executable, help="Python executable used to run FLARE scripts.")
    parser.add_argument("--gpu", default="0")
    parser.add_argument("--top-k", default=5, type=int)
    parser.add_argument("--timeout-seconds", type=int)
    parser.add_argument("--keep-work", action="store_true")
    parser.add_argument("--flare-num-workers", type=int)
    parser.add_argument("--flare-batch-size", type=int)


def _cmd_init(args):
    store = EdgeStore(args.state_dir)
    store.init()
    print(to_pretty_json({"state_dir": str(store.state_dir), "db_path": str(store.db_path)}))
    return 0


def _cmd_register(args):
    store = EdgeStore(args.state_dir)
    enrollment = store.register_sample(
        image_path=args.image,
        subject_id=args.subject_id,
        finger_id=args.finger_id,
        sample_id=args.sample_id,
        capture_mode=args.capture_mode,
        copy_raw=not args.link_raw,
    )
    print(to_pretty_json(enrollment.as_dict()))
    return 0


def _cmd_list(args):
    store = EdgeStore(args.state_dir)
    enrollments = store.list_enrollments(subject_id=args.subject_id, finger_id=args.finger_id)
    print(to_pretty_json({"enrollments": enrollments_as_dicts(enrollments)}))
    return 0


def _cmd_match(args):
    store = EdgeStore(args.state_dir)
    gallery = store.list_enrollments(subject_id=args.subject_id, finger_id=args.finger_id)
    result = _run_match(args, args.probe_image, gallery)
    print(to_pretty_json(result))
    return 0


def _cmd_jetson_trt_match(args):
    from .jetson_trt_runner import JetsonTrtExecutionError, JetsonTrtRunner

    store = EdgeStore(args.state_dir)
    gallery = store.list_enrollments(subject_id=args.subject_id, finger_id=args.finger_id)
    try:
        runner = JetsonTrtRunner(worker_root=args.worker_root, engine_path=args.engine)
        result = runner.match(
            probe_image=args.probe_image,
            gallery=gallery,
            top_k=args.top_k,
            cache_dir=args.state_dir / "embedding_cache",
            use_cache=not args.no_cache,
        )
    except JetsonTrtExecutionError as exc:
        print(to_pretty_json(exc.as_dict()))
        return 2
    print(to_pretty_json(result))
    return 0


def _cmd_jetson_trt_service(args):
    from .jetson_trt_service import run_service as run_jetson_trt_service

    run_jetson_trt_service(args.host, args.port)
    return 0


def _cmd_find_pair(args):
    pair = find_pair(
        nist_root=args.nist_root,
        manifest=args.manifest,
        preferred_subject=args.preferred_subject,
        preferred_finger=args.preferred_finger,
    )
    print(to_pretty_json(pair.as_dict()))
    return 0


def _cmd_demo_pair(args):
    if args.reset_state and args.state_dir.exists():
        shutil.rmtree(args.state_dir)
    pair = find_pair(
        nist_root=args.nist_root,
        manifest=args.manifest,
        preferred_subject=args.preferred_subject,
        preferred_finger=args.preferred_finger,
    )
    store = EdgeStore(args.state_dir)
    enrollment = store.register_sample(
        image_path=pair.gallery_image,
        subject_id=pair.subject_id,
        finger_id=pair.finger_id,
        capture_mode="mock_pair_gallery",
        metadata={"pair_source": pair.source},
    )
    result = _run_match(args, pair.probe_image, [enrollment])
    payload = {
        "pair": pair.as_dict(),
        "registered_gallery": enrollment.as_dict(),
        "match": result,
    }
    print(to_pretty_json(payload))
    return 0


def _cmd_sensor_probe(args):
    print(to_pretty_json(probe_sensor()))
    return 0


def _cmd_sensor_preview_monitor(args):
    result = monitor_ibscan_preview(
        driver_root=args.driver_root,
        lib_path=args.lib_path,
        nfiq2_lib_path=args.nfiq2_lib_path,
        duration=args.duration,
        sample_interval=args.sample_interval,
        output_image=args.output_image,
    )
    print(to_pretty_json(result))
    return 0 if result["ok"] else 1


def _cmd_sensor_capture(args):
    result = capture_ibscan(
        driver_root=args.driver_root,
        lib_path=args.lib_path,
        nfiq2_lib_path=args.nfiq2_lib_path,
        mode=args.mode,
        capture_duration=args.capture_duration,
        wait_for_finger_timeout=args.wait_for_finger_timeout,
        output_image=args.output_image,
        output_dir=args.output_dir,
        debug_preview_image=args.debug_preview_image,
        state_dir=args.state_dir,
        subject_id=args.subject_id,
        finger_id=args.finger_id,
        sample_id=args.sample_id,
    )
    print(to_pretty_json(result))
    return 0 if result["ok"] else 1


def _cmd_artifact_refresh(args):
    result = refresh_manifest(
        artifact_dir=args.artifact_dir,
        model_family=args.model_family,
        runtime=args.runtime,
        manifest_name=args.manifest,
    )
    print(to_pretty_json(result))
    return 0


def _cmd_artifact_list(args):
    print(to_pretty_json(list_artifacts(args.artifact_dir, args.manifest)))
    return 0


def _cmd_artifact_validate(args):
    result = validate_artifact(args.artifact_dir, args.manifest)
    print(to_pretty_json(result))
    return 0 if result["ok"] else 1


def _cmd_artifact_benchmark(args):
    result = benchmark_artifact_engines(
        artifact_dir=args.artifact_dir,
        manifest_name=args.manifest,
        trtexec=args.trtexec,
        duration_seconds=args.duration_seconds,
        warm_up_ms=args.warm_up_ms,
        iterations=args.iterations,
        timeout_seconds=args.timeout_seconds,
        engine_filters=args.engines,
    )
    print(to_pretty_json(result))
    return 0 if result["ok"] else 1


def _cmd_edge_status(args):
    result = collect_edge_status(
        device_id=args.device_id,
        mode=args.mode,
        state_dir=args.state_dir,
        artifact_dir=args.artifact_dir,
        manifest_name=args.manifest,
        flare_root=args.flare_root,
        flare_python=args.flare_python,
        trtexec=args.trtexec,
        benchmark_artifacts=args.benchmark_artifacts,
        sensor=not args.skip_sensor,
    )
    print(to_pretty_json(result))
    return 0 if result["health"]["status"] in ("healthy", "degraded") else 1


def _cmd_online_sample_plan(args):
    print(to_pretty_json(_online_qc_payload(include_sample=True)))
    return 0


def _cmd_online_qc(args):
    payload = _online_qc_payload(include_sample=False)
    print(to_pretty_json(payload))
    return 0 if payload["ok"] else 1


def _online_qc_payload(include_sample):
    from .online_deploy import build_deploy_plan
    from .online_dvc import DvcLayout, DvcRemoteConfig, GallerySyncPlan
    from .online_protocol import (
        ComputeCapability,
        DriverPackage,
        DvcShard,
        JobSpec,
        ModelVersion,
        NetworkAddress,
        NodeRegistration,
        ROLE_COMPUTE,
        ROLE_OFFLINE_UI,
        ROLE_SENSOR,
        SensorCapability,
        Topic,
        TRANSPORT_LAN,
        to_dict,
    )
    from .online_registry import OnlineRegistry
    from .online_scheduler import OnlineScheduler

    registry = OnlineRegistry()
    layout = DvcLayout()
    dvc_remote = DvcRemoteConfig(endpoint_url="http://minio:9000")

    matching_model = registry.upsert_model(
        ModelVersion(
            model_id="flare-mdgtv2-trt-fp16-v1",
            name="FLARE MDGTV2 TensorRT FP16",
            family="FLARE",
            backend="tensorrt",
            dvc_path=layout.model_path("flare", "mdgtv2-trt-fp16-v1"),
            engine_path="models/flare/mdgtv2-trt-fp16-v1/model.fp16.engine",
            precision="fp16",
            active=True,
        )
    )
    pad_model = registry.upsert_model(
        ModelVersion(
            model_id="omfr-pad-trt-fp16-v1",
            name="OMFR PAD TensorRT FP16",
            family="OMFR",
            backend="tensorrt",
            dvc_path=layout.model_path("omfr", "pad-trt-fp16-v1"),
            engine_path="models/omfr/pad-trt-fp16-v1/pad.fp16.engine",
            precision="fp16",
            active=True,
        )
    )

    x64_driver = registry.upsert_driver(
        DriverPackage(
            driver_id="ibscan-ultimate-4.3.0-x64",
            sensor_type="ibscan",
            version="4.3.0",
            os="ubuntu",
            arch="x86_64",
            docker_image="fingerprint/ibscan-agent:x64-4.3.0",
            package_uri="s3://fingerprint-dvc/drivers/ibscan/IBScanUltimate_x64_4.3.0.zip",
            required_devices=["/dev/bus/usb"],
            smoke_test_command=["fingerprint-edge", "sensor-probe"],
        )
    )
    arm_driver = registry.upsert_driver(
        DriverPackage(
            driver_id="ibscan-ultimate-4.3.0-arm64",
            sensor_type="ibscan",
            version="4.3.0",
            os="ubuntu",
            arch="aarch64",
            docker_image="fingerprint/ibscan-agent:arm64-4.3.0",
            package_uri="s3://fingerprint-dvc/drivers/ibscan/IBScanUltimate_armv8a_4.3.0.zip",
            required_devices=["/dev/bus/usb"],
            smoke_test_command=["fingerprint-edge", "sensor-probe"],
        )
    )

    jetson_a = registry.register_node(
        NodeRegistration(
            node_id="jetson-a",
            hostname="jetson-a",
            roles=[ROLE_SENSOR, ROLE_COMPUTE, ROLE_OFFLINE_UI],
            network=NetworkAddress(lan_ip="192.168.10.11", tailscale_ip="100.64.0.11"),
            sensors=[
                SensorCapability(
                    sensor_id="ibscan-left",
                    sensor_type="ibscan",
                    driver_id=arm_driver.driver_id,
                    preview_fps=15,
                    status="ready",
                )
            ],
            compute=ComputeCapability(
                gpu=True,
                tensorrt=True,
                arch="aarch64",
                max_concurrent_jobs=1,
                active_jobs=1,
                full_gallery=True,
                active_model_id=matching_model.model_id,
                model_ids=[matching_model.model_id, pad_model.model_id],
            ),
        )
    )
    pc_sensor = registry.register_node(
        NodeRegistration(
            node_id="pc-sensor-b",
            hostname="pc-sensor-b",
            roles=[ROLE_SENSOR],
            network=NetworkAddress(lan_ip="192.168.10.21", tailscale_ip="100.64.0.21"),
            sensors=[
                SensorCapability(
                    sensor_id="ibscan-desk",
                    sensor_type="ibscan",
                    driver_id=x64_driver.driver_id,
                    preview_fps=20,
                    status="ready",
                )
            ],
        )
    )
    jetson_c = registry.register_node(
        NodeRegistration(
            node_id="jetson-c",
            hostname="jetson-c",
            roles=[ROLE_COMPUTE, ROLE_OFFLINE_UI],
            network=NetworkAddress(lan_ip="192.168.10.12", tailscale_ip="100.64.0.12"),
            compute=ComputeCapability(
                gpu=True,
                tensorrt=True,
                arch="aarch64",
                max_concurrent_jobs=1,
                active_jobs=0,
                full_gallery=True,
                active_model_id=matching_model.model_id,
                model_ids=[matching_model.model_id, pad_model.model_id],
            ),
        )
    )

    shard = registry.upsert_shard(
        DvcShard(
            shard_id="gallery-full-v1",
            dvc_path=layout.full_gallery_path("v1"),
            assignment="full_gallery",
            sample_count=3000,
            template_count=3000,
            version="v1",
        )
    )
    sync_plan = GallerySyncPlan(
        model_id=matching_model.model_id,
        gallery_version=shard.version,
        dvc_paths=[matching_model.dvc_path, pad_model.dvc_path, shard.dvc_path],
        full_gallery=True,
    )
    job = JobSpec(
        job_id="identify-demo-001",
        job_type="identify",
        sensor_node_id=pc_sensor.node_id,
        sensor_id="ibscan-desk",
        model_id=matching_model.model_id,
        top_k=5,
        max_latency_seconds=5.0,
    )
    decision = OnlineScheduler(registry).schedule(job)
    deploy_plan = build_deploy_plan(
        deployment_id="deploy-demo-001",
        node=jetson_c,
        docker_image="fingerprint/edge-agent:ubuntu22.04-cuda",
        models=[matching_model, pad_model],
        drivers=[],
        dvc_paths=sync_plan.dvc_paths,
        env_keys=["MQTT_URL", "MINIO_ENDPOINT", "DVC_REMOTE"],
    )

    checks = []

    def add_check(name, ok, detail):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    add_check(
        "sensor_driver_registered",
        registry.driver_for_sensor("ibscan", "ubuntu", "x86_64") is not None
        and registry.driver_for_sensor("ibscan", "ubuntu", "aarch64") is not None,
        "IBScan x64 and arm64 driver packages are resolvable.",
    )
    add_check(
        "active_matching_model",
        registry.active_model("FLARE", "tensorrt") is not None,
        "Server has one active FLARE TensorRT model.",
    )
    add_check(
        "full_gallery_compute",
        all(node.compute and node.compute.full_gallery for node in registry.compute_nodes(matching_model.model_id)),
        "All compute nodes keep the full gallery shard for the first scale target.",
    )
    add_check(
        "direct_lan_schedule",
        decision.route.transport == TRANSPORT_LAN and decision.route.direct and decision.compute_node_id == "jetson-c",
        "PC sensor schedules identify job directly to the least-busy LAN Jetson.",
    )
    add_check(
        "latency_budget",
        decision.estimated_latency_seconds <= job.max_latency_seconds,
        "Estimated online identify path stays within the 5s online budget.",
    )
    dvc_commands = dvc_remote.dvc_commands()
    add_check(
        "dvc_minio_remote",
        any("endpointurl http://minio:9000" in command for command in dvc_commands),
        "DVC remote is configured against MinIO.",
    )
    add_check(
        "deploy_smoke_tests",
        deploy_plan.rollback_on_failure and "model-load" in deploy_plan.smoke_tests and "identify-smoke" in deploy_plan.smoke_tests,
        "Deployment plan has rollback and model smoke tests.",
    )
    add_check(
        "mqtt_topics",
        Topic.render(Topic.JOB_REQUEST, job_id=job.job_id) == "jobs/identify-demo-001/request",
        "MQTT topic templates render deterministically.",
    )

    payload = {
        "ok": all(check["ok"] for check in checks),
        "checks": checks,
        "decision": to_dict(decision),
        "dvc": {
            "layout": layout.manifest(),
            "remote_commands": dvc_commands,
            "pull_commands": sync_plan.pull_commands(),
        },
        "deploy_plan": to_dict(deploy_plan),
    }
    if include_sample:
        payload["sample_registry"] = {
            "nodes": [to_dict(node) for node in [jetson_a, pc_sensor, jetson_c]],
            "models": [to_dict(model) for model in [matching_model, pad_model]],
            "drivers": [to_dict(driver) for driver in [x64_driver, arm_driver]],
            "shards": [to_dict(shard)],
        }
    return payload


def _run_match(
    args,
    probe_image,
    gallery,
):
    runner = FlareRunner(
        flare_root=args.flare_root,
        python_executable=args.python,
        gpu=args.gpu,
        pose="VotingPose",
        num_workers=args.flare_num_workers,
        batch_size=args.flare_batch_size,
    )
    return runner.match(
        probe_image=probe_image,
        gallery=gallery,
        work_root=args.work_dir,
        keep_work=args.keep_work,
        top_k=args.top_k,
        timeout_seconds=args.timeout_seconds,
    )


if __name__ == "__main__":
    raise SystemExit(main())
