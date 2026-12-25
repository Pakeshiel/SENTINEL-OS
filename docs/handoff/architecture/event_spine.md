# Event Spine — Historical Contract

Bootstrap 015: `PersistedEventIntegrityError` was added/exported. `_row_to_envelope()` reconstructs persisted envelopes and validates canonical UTC persistence and admission invariants. Intended changes were in storage `__init__.py`, `spine.py`, and `test_core_models.py`.

Bootstrap 018: envelope `schema_version` defaults to 1 and is immutable; spine rejects other versions; persistence reconstructs it; database schema version is separate. No implementation changes were authorized at that checkpoint.

Not captured yet: exact event fields, IDs, timestamp semantics, ordering, idempotency, transaction boundaries, append-only behavior, query API, SQL DDL, indexes. Extract from local source/tests; do not infer.
