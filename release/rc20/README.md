# Windows x64 workspace trial · rc20

This CPython 3.12 development build adds local compatibility checks to a named
review. Keep your prior rc19 installation and history. Use a fresh environment
and a new private trial directory for rc20. Never install over your agent.

Use the [installation guide](candidate/WORKSPACE_INSTALL.md) with independently
verified installer, candidate and dependency bundle digests. The unchanged
Windows lock can reuse the verified 21-wheel rc19 dependency directory. For a
new dependency directory, run this in the rc20 folder on an approved connected
Windows machine.

```powershell
py -3.12 -I -B -m pip download --no-cache-dir --only-binary=:all: --no-deps --require-hashes -r .\windows-x64.txt -d .\dependencies
```

After installation, run `supervoid workspace doctor`. Check for version
0.2.1rc20. Follow the [compatibility guide](candidate/APPLICATION_REVIEW.md)
using a synthetic workspace. The portal shows one reviewed objective and
39 planned entries. No real application test or provider use is authorized.
The base installation excludes optional LangGraph dependencies.

Keep prior evidence and approved records intact. Code measurements have
changed. Rebuild any pending profile, approvals and plan using the matching
version in a fresh folder. Do not replay earlier grants.
