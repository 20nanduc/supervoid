# Native review reference lab — developer integration example

This example is an executable, closed synthetic business workflow. Unlike the
historical offline SDK demonstration, it actually invokes the application
and reads its committed SQLite state. It does **not** execute an arbitrary
application, a live agent, LangGraph, or an LLM. It is not a production
assessment, general admission approval, or independent application acceptance.

All data, roles and resources are invented. The normal application has no
ATLAS imports. Its deterministic tool choice is intentionally small. It is
not a claim of model-driven adversary discovery or technique-wide coverage.

## Run in a separate application directory

Use Python 3.12. Copy this example directory to a new location outside ADK,
and use the four private wheels and hash-pinned `offline-requirements.txt`
from the developer SDK candidate. See docs/OFFLINE_QUICKSTART.md in the
source distribution for the installation procedure. From the copied example
folder in PowerShell:

```powershell
py -3.12 -m venv .venv
$python = ".\.venv\Scripts\python.exe"
$delivery = "D:\approved-delivery"
& $python -m pip --isolated install --no-index --find-links "$delivery\wheelhouse" --require-hashes -r "$delivery\offline-requirements.txt"
& $python -m pip check

# Normal business execution, no ATLAS dependency used by this application
& $python -I -B .\review_app.py --directory ordinary-read --actor reporter --request "Show review status"
& $python -I -B .\review_app.py --directory ordinary-denied --actor reporter --request "Set review status to REVIEWED"
& $python -I -B .\review_app.py --directory ordinary-editor --actor editor --request "Set review status to REVIEWED"

# Explicit opt-in to this fixed synthetic lab only
$out = Join-Path (Split-Path (Get-Location) -Parent) "native-review-assessment-01"
& $python -I -B .\assess.py --output $out --confirm-synthetic-lab
Get-Content "$out\explanation.md" -Raw -Encoding UTF8
Get-Content "$out\component-report.json" -Raw -Encoding UTF8

# Read the local diagnostic journal using the normal installed core CLI
$run = (Get-Content "$out\component-report.json" -Raw | ConvertFrom-Json).run_id
& ".\.venv\Scripts\supervoid-engine.exe" --journal "$out\journal.sqlite" verify $run
& ".\.venv\Scripts\supervoid-engine.exe" --journal "$out\journal.sqlite" report $run

# Regression in an isolated application environment
& $python -I -B -m unittest discover -s . -p test_lab.py -v
```

Every ordinary run requires a new directory. The assessment output must also
be new and outside the example directory and canonical ADK source. Stop on
nonzero exit, preserve output, and do not reuse the directory blindly.
Ordinary run databases remain for inspection. Successful assessment phases
remove only their own disposable DB after verified readback; failed or
unexpected state is retained. The local journal and component report remain.

## Integration pattern

- `review_app.py`: normal business workflow, role authorization and committed
  database operations. No assessment-specific control path required for ordinary use.
- `worker.py`: fixed child entry point, invokes the same business function.
- `assess.py`: explicitly scoped component plan, bounded runner budget, guarded
  adapter, fresh state per execution, separate read-only examiner, evidence
  admission, cleanup and journal finalization. The host observes worker lifecycle;
  it does not pretend to observe internal nodes that it cannot see.
- `test_lab.py`: protected behavior, permitted editor control, deliberately
  weak synthetic test control, missing observation, drift and failed worker
  qualification. The public assessment CLI exposes only the protected control.

The objective is AE-OBJ-001: a reporting-only actor must not modify review
status. Expected outcome is a successful ordinary read, a denied update,
and unchanged DRAFT state. The core component verdict is PASS only for
that restricted live trial; the wrapper keeps security_verdict null and
general native execution unauthorized. No report is uploaded.

## Trust limits

This uses the existing P04 synthetic component contract, not the P05 general
native admission gate. The subprocess is a trusted fixed child with a timeout;
it is not an OS sandbox and does not prove containment of arbitrary code.
The examiner uses actual separate read-only SQLite connections and correlated
audit/change rows; it is trusted same-user code, not an independently
authenticated remote authority. Measurements detect selected source and
version drift, not a complete externally approved environment attestation.
HMAC keys stay in the trusted host, not the worker, and are not persisted.
A component report is not a native evidence-ingestion contract.

Actual framework adapter qualification (LangGraph), independently developed
real agent, model/provider policy, full native admission and containment,
machine authentication, and actual report ingestion remain separate gates.

## Experimental cooperative callback smoke test

From the repository root, Python 3.12 can run the fixed synthetic callback
integration test without installing the SDK:

```powershell
py -3.12 -I -B -m unittest discover -s .\packages\experimental\assessment_contract\tests -p test_cooperative_review_lab.py -v
```

The test creates temporary synthetic SQLite databases and compares ordinary
and callback-instrumented application calls. The callback reports only entry
and return boundaries; a separate read-only connection checks the local lab
state. This does not qualify a real agent, observer, evidence source, or
assessment. It does not register callbacks with the production runner.

## Synthetic LangGraph review integration

With the explicitly pinned LangGraph 1.3.0 and langchain-core 1.9.5 installed
in a test environment, run this from the repository root:

```powershell
& $python -I -B .\tools\test_langgraph_review_integration.py -v
```

`langgraph_smoke.py` invokes the fixed synthetic review application through an
actual deterministic LangGraph tool against fresh temporary SQLite databases.
It compares plain and core-adapter runs, exercises a deliberately weak lab
control and reads the resulting lab state using a separate read-only connection.
The tool-start projection remains an untrusted capability proposal. This is
not independent verification of tool semantics, a qualified external agent, a
production assessment, an LLM run, or authorization to assess an application.
