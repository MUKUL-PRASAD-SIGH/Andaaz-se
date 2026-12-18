# Andaaz Se — Team Decisions Log (T+0 to T+2)

| Decision ID | Topic | Frozen Choice | Rationale & Code Location |
|---|---|---|---|
| **D-01** | MVP Demo Route | Route C (`fixtures/synthetic-demo/`) for baseline tests, with Route A (`creator_permission`) / Route B (`licensed`) supported in schema | Ensures deterministic QA without unpermitted social video downloads (`docs/attribution.md`). |
| **D-02** | Supported Languages | `hi-IN` and `en-IN` only (`SupportedLanguage`) | Rejects unsupported languages with `UNSUPPORTED_LANGUAGE` and never fabricates translations (`validator.py`). |
| **D-03** | Session Ownership Auth | Per-session short-lived `ownerToken` (`X-Session-Token` / `Bearer`) instead of full user accounts | Meets cut-order option #5 in `plan.md` while enforcing `403` ownership checks on every request. |
| **D-04** | Private Export Format | Both Markdown (`exportFormat=markdown`) and printable escaped HTML (`exportFormat=html`) | Covers cut-order option #4 in `plan.md` without heavy PDF tooling (`domain.py`). |
| **D-05** | Default Retention TTL | 30 days default (`retentionDays` configurable 1–90, plus immediate `DELETE /v1/sessions/{id}`) | Matches PRD suggestion and guarantees deletion safety net (`api.py`, `fake_adapters.py`). |
| **D-06** | Step Mutations Surface | Multiplex `EDIT`, `APPROVE`, `FLAG`, `MERGE`, `SPLIT`, `ADD_EDITOR_STEP` on frozen `PATCH /v1/sessions/{id}/steps/{stepId}` | Delivers full P1 editing UX without expanding beyond the 7 frozen API paths. |
| **D-07** | Contract Parity Verification | Python Pydantic v2 + TypeScript enums/interfaces + OpenAPI 3.1 + `jsonschema` runtime checks | Prevents field-name or enum drift across P1, P2, P3, and P4 (`tests/test_contracts_parity.py`). |
