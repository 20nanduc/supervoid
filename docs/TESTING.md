# Testing

Verify exact archive hash and inventory before testing. Use an external fresh environment and preserve original state. The parent Fix 06 audit records 258 checks across distinct listed groups; repeated archive reruns were not counted again. Those results apply to that archive. Current Fix 08 executed evidence is in the delivered qualification record.

| Scope | Procedure |
| --- | --- |
| Installed offline SDK | Fresh four-wheel hash-pinned install, pip check, atlas-offline demo and reports, installed CLI tests |
| Source fixture tests | atlas-dev --adk SOURCE qualify-fixtures (22 tests) |
| Backend and frontend build | tools/build_local.py using an external new output, verified wheelhouse and Node 22.22.0 (116 backend, 52 frontend logic, TypeScript and Vite required) |
| Static guide consistency | tools/verify_documentation.py (full installed companion environment and Node 22+ with TypeScript stripping; no platform startup) |
| Local deterministic native component | Separate copy of the reference lab, normal controls and bounded lab tests |
| Verified synthetic synchronization | examples/verified_sync_lab/test_sync.py in disposable local SQLite/HTTP lab, using installed SDK and approved backend dependencies |
| Real deployment and independent application | Owner acceptance and Fix 08; not satisfied by any of the above |

The verified sync lab must have port 8766 free and must not target an initialized owner platform. Full PostgreSQL, production browser, provider-backed independent agent, authentic native evidence, containment and actual synchronization gates remain unqualified. See [Integrated owner acceptance](INTEGRATED_ACCEPTANCE.md).
