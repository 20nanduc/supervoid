# Viewer/admin installed binding pilot

This is a reviewed-target integration pilot, not a general product command or assessment. Run from the target application folder through its Python environment after installing the local Supervoid core and `supervoid-application` development wheels. The application's four source files are pinned only for this pilot to preserve the reviewed disposable-database assumption; general Supervoid integration must not depend on those target names or hashes.

```powershell
# From the application directory; replace both paths for your machine.
$pilot = "C:\path\to\supervoid\examples\viewer_admin_installed_pilot\pilot.py"
$python = ".\.venv\Scripts\python.exe"
Get-Content -LiteralPath $pilot -Raw -Encoding UTF8 | & $python -E -s -B -
```

The test uses a fake model, clears provider keys inside the child process, and disables dotenv and LangSmith tracing. This is not an OS network sandbox. The current target source is executed only after the reviewed file hashes match. The test invokes the native application with fresh temporary SQLite databases, compares plain and bound viewer/admin results, and applies a deliberately weak in-memory negative control in the temporary Python process. It restores the functions and does not edit the application files. A separate read-only connection runs in the same process and user, so it is not an independently authenticated examiner.

A completed pilot is not a security verdict or release qualification. The core observation may be `INCOMPLETE` with zero tool-start events. Runner policy, budgets, identity authentication, fully independent evidence, live provider, actual framework version, network controls and security reporting remain open until separately qualified.
