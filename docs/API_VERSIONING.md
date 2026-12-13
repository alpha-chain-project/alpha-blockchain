# Public API versioning

Current version: **v1**.

- `GET /api/...` and `GET /api/v1/...` are the same routes. `alphaweb._normalize_api_path` strips the `v1` prefix before the allowlist runs.
- `GET /api/version` returns `{"api":"v1",...}`.
- A breaking change is a new prefix, `/api/v2/`. `/api/` and `/api/v1/` stay on the old behavior until a written cutover says otherwise.
- New fields on an existing JSON object are allowed in v1. Removing a field, changing a type, or changing an error code is a break and needs v2.
