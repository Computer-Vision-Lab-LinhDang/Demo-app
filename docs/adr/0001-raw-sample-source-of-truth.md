# ADR 0001: Raw Samples Are The Source Of Truth

## Status

Accepted for initial architecture.

## Context

The platform must support multiple fingerprint models such as FLARE, OMFR, DMD,
and future PAD/verify/identify variants. These models may use different input
sizes, preprocessing, embedding dimensions, and similarity metrics.

If the system stores only embeddings, a model upgrade can make old enrollment
data unusable.

## Decision

The system stores raw fingerprint samples and capture metadata durably.
Embeddings are derived artifacts tied to:

- `model_id`
- `model_version`
- `preprocess_version`
- `embedding_dim`
- `embedding_metric`

## Consequences

Benefits:

- Re-extract embeddings after model upgrades.
- Run multiple models side-by-side.
- Rebuild indexes without re-enrollment.
- Keep forensic auditability.

Costs:

- Requires encrypted object storage.
- Requires retention and privacy policy.
- Requires embedding backfill jobs after model changes.

## Implementation Notes

On Jetson, raw samples can initially be stored in an encrypted local object
directory with metadata in SQLite. Server-side storage should move to object
storage such as S3-compatible MinIO/S3 with metadata in Postgres.
