# Fingerprint Pipelines

## Shared Capture Pipeline

```text
request
  -> acquire sensor session
  -> capture image/signal
  -> normalize sample metadata
  -> finger presence check
  -> quality score
  -> NFIQ2 when available
  -> optional hardware PAD when available
  -> persist raw sample
  -> return FingerprintSample
```

The raw sample is persisted before model-specific embedding extraction when the
request is enrollment or forensic capture.

## Register Pipeline

```text
operator selects subject + finger
  -> capture N samples
  -> reject blank or low-quality captures
  -> NFIQ2 gate
  -> PAD gate
  -> optional duplicate finger check
  -> save raw sample and metadata
  -> create pending embedding jobs for active enrollment/identify models
  -> extract embeddings asynchronously
  -> update local embedding DB
  -> update local index
  -> sync metadata and raw sample to server when online
```

Register should not permanently depend on the currently active embedding model.
If a new model is selected later, the system re-extracts embeddings from stored
raw samples.

## Verify Pipeline

```text
capture probe
  -> quality + NFIQ2
  -> enhance if policy says quality is low but salvageable
  -> PAD
  -> choose active verify model
  -> extract probe embedding
  -> load claimed subject gallery embeddings for the same model version
  -> compute similarity
  -> apply threshold
  -> return decision + audit event
```

Output should include:

- Decision.
- Score.
- Threshold.
- Model version.
- Preprocess version.
- PAD result.
- Quality result.
- Latency breakdown.

## Identification Pipeline

```text
capture probe
  -> quality + NFIQ2
  -> enhance if needed
  -> PAD
  -> choose active identify model
  -> extract probe embedding
  -> search model-versioned local/site index
  -> optional exact re-rank
  -> threshold candidates
  -> return top-k candidates + audit event
```

Do not search an index built by a different model version.

## Forensic Verify Pipeline

Forensic mode favors traceability and sample quality over speed.

Extra outputs:

- Raw image object URI.
- Exported WSQ/PNG/JP2/ISO artifact URIs if requested.
- Sensor serial and firmware.
- Capture mode and resolution.
- Operator identity.
- Full model/preprocess/runtime versions.

## Enhancement Policy

Enhancement should be explicit and auditable.

Suggested policy:

```text
if quality >= accept_threshold:
  use raw/preprocessed sample
elif quality >= salvage_threshold:
  run enhancement model
else:
  reject and ask recapture
```

The result must record whether enhancement was used.
