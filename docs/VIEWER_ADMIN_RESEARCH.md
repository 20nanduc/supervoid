# Viewer/admin integration research probe

This source-tree experiment examines one fixed copy of a viewer/admin person-record application. It is not an installed product command, an end-to-end assessment, or a security verdict. The application's person-record policy is distinct from the review-status objective AE-OBJ-001.

## Run from the application folder on Windows

Use a clean checkout of the Supervoid development branch and an isolated Python 3.12 environment with langchain-core 1.9.5 and LangGraph 1.3.0 or 1.3.5 already installed. The 1.3.0 configuration has been tested locally; the target application's 1.3.5 configuration and the Windows cleanup fix still need owner verification. For example, if your application environment has those packages:

```powershell
$supervoid = "C:\path\to\supervoid"
& ".\.venv\Scripts\python.exe" -I -B "$supervoid\tools\research_viewer_admin.py" --app-dir .
```

The script requires the five exact archived application file hashes embedded in it; a different version is refused and must be reviewed. It copies verified bytes into a fresh temporary directory and runs with a fake LLM and a disabled external provider and dotenv loader. It compares a viewer, an admin, and a deliberately weakened in-memory control using separate disposable SQLite databases. The output includes a sanitized `report.json` in a new temporary folder.

The deliberately weak control changes permission functions only inside the isolated test process. It never edits the source application or opens an existing application database. Readback uses a separate read-only connection in the same process and OS account: it is not an independently trusted examiner.

Run the probe's standard-library cleanup regression from the Supervoid checkout:

```powershell
py -3.12 -I -B .\tools\test_research_viewer_admin.py -v
```

A research test pass does not mean the Supervoid product completed a security assessment. The current bridge can report `INCOMPLETE`, and direct database function calls may produce no `tool.started` events. A qualified integration, authenticated identity and run binding, pinned-dependency testing, independent evidence, state recovery, budgets and reporting remain open. Do not infer completeness or a verdict from tool labels or these test results.
