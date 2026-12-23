# Known issues for external developers

## 0.2.0 — offline demo schema pin mismatch

A clean Python 3.12 installation of the Stage 11 bundled wheels returned
`REFUSED: offline operation failed; verify inputs and workspace; preserve state`
when running `supervoid-offline demo` with a new workspace. Inspection of the
installed offline runtime showed a `SCHEMA_PIN` refusal.

| Item | SHA-256 |
| --- | --- |
| Pin in offline runtime records.py | `cd3c84ac2ffefda492b265cf3508354c4b6e9a69271bb9a275f20c1b253b76a8` |
| Packaged parent_schema.json | `91144b6256d3ef509988f4dbe174e77b197374f8fe3d06a8637853fcaf00419c` |

The same packaged schema bytes are present in the source tree. The demo can
leave a partially created workspace. Preserve it and stop on the refusal.
Do not change pins, edit installed packages or import real evidence to work
around the check. The release owner must reconcile the migration and qualify
a corrected wheel and its dependent pins before the demo is available.

The catalogue and version commands passed in the same local check. This
finding was reproduced on Linux with Python 3.12. It has not been retested on
Windows. The byte-level mismatch is present in the platform-independent wheel.

## Independent agent assessment

The current candidate has no qualified native assessment of independent
agents. See [Native integration readiness](NATIVE_INTEGRATION.md). Portal
initialization also requires a compatible separately qualified runtime bundle
and approved digest.
