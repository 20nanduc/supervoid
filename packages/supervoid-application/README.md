# Application graph binding: development candidate

This separate installable candidate preserves a native graph's returned value while exposing the existing core adapter's structured observation. It is not the assessment runner, a security verdict, an authorization boundary, or a supported general adapter. The application owner must authorize and isolate runs; the existing runner and policy controls remain responsible for assessment execution.

The wrapper is one-use and requires a fresh `ExecutionRef` for every run. Its `invoke` returns the native result or propagates the native exception; `observation` retains the core adapter status separately. An `INCOMPLETE` observation is not a success finding. The core adapter snapshots inputs and changes native configuration, so transparent behavior is not guaranteed; qualify output, side effects, errors, state, concurrency, lifecycle and cleanup against each target. The binding does not add lifecycle markers or fabricate tool events.

This package's pinned core dependency can be installed from a local Git worktree or verified offline wheelhouse. LangGraph and its dependencies must be supplied separately; there is no claim of compatibility with the target's declared version until tested. No network access or model is initiated by this package, but the native application itself may do so.

## Local development installation

The candidate has a separate development wheel in `dev-wheelhouse`. It is not an official release and does not add the package to the existing Supervoid entry point or runner. It is intended for local qualification. Check the Git source checkout is the intended reviewed commit. From the Supervoid checkout on Windows, use a **new** virtual environment outside the repository:

```powershell
py -3.12 -I -B .\tools\verify_migrated_sources.py
py -3.12 -I -B .\packages\supervoid-application\verify_wheel.py
py -3.12 -m venv C:\path\to\new-test-venv
$python = "C:\path\to\new-test-venv\Scripts\python.exe"
& $python -I -B -m pip --isolated install --no-index --no-deps `
    .\release\wheelhouse\supervoid_engine-1.0.0-py3-none-any.whl `
    .\packages\supervoid-application\dev-wheelhouse\supervoid_application-0.1.0.dev1-py3-none-any.whl
& $python -I -B -m pip check
& $python -I -B .\packages\supervoid-application\tests\test_binding.py -v
```

Stop on any error. The verifier compares source payload and wheel metadata; it does not authenticate the publisher. A dependency-complete LangGraph environment is needed separately for `tests/test_langgraph_binding.py` and actual-agent trials. The full Supervoid developer entry package has additional dependencies and is not installed by this subset example. The wheel and this package must be requalified when source or build versions change.

## Caller interface

The owner supplies an already constructed native graph and a unique typed `ExecutionRef`. In an explicitly authorized isolated run, construct `BoundObservedGraph(graph, execution)`, pass that object where the application expects an object with `invoke`, then inspect `binding.observation` after the call. The return value is the graph result; native exceptions propagate. The existing adapter can return incomplete or error observation even when application code ran. Do not reuse a binding or an execution ID. A binding is not globally replay-protected and does not independently authenticate the reference, enforce budgets, or verify a resource. It does not enable target execution by the Supervoid runner.
