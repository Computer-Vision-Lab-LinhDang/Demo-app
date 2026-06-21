# Data Model Draft

This is a first-pass domain model. It is intentionally technology-neutral.

## Subject

```text
subject_id
external_id
full_name
department
status
created_at
updated_at
```

## Fingerprint Sample

```text
sample_id
subject_id
finger_position
capture_mode
sensor_id
sensor_vendor
sensor_serial
sensor_firmware
width
height
dpi
format
raw_object_uri
raw_sha256
quality_score
nfiq2_score
pad_result_id
captured_at
captured_by
edge_device_id
orchestrator_id
```

## Embedding

```text
embedding_id
sample_id
subject_id
model_id
model_version
preprocess_version
embedding_dim
embedding_metric
embedding_blob_uri_or_bytes
embedding_sha256
created_at
status
```

## Index

```text
index_id
model_id
model_version
preprocess_version
embedding_metric
embedding_count
artifact_uri
source_embedding_cutoff
created_at
activated_at
```

## Recognition Event

```text
event_id
request_id
mode: verify | identify | forensic_verify | register
probe_sample_id
claimed_subject_id
matched_subject_id
matched_sample_id
score
threshold
decision
model_id
model_version
preprocess_version
index_id
quality_score
nfiq2_score
pad_decision
enhancement_used
latency_ms
edge_device_id
operator_id
created_at
```

## Sensor Runtime

```text
sensor_runtime_id
vendor
name
version
arch
supported_usb_ids
library_manifest
capabilities
checksum
created_at
```

## Device Runtime State

```text
device_id
active_model_set_id
active_sensor_runtime_id
active_index_id
desired_deployment_id
last_heartbeat_at
last_benchmark_report_id
status
```
