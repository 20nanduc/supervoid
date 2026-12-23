# Install Supervoid from GitHub

This candidate uses Python 3.12. The repository contains the eight qualified
internal wheels in `release/wheelhouse`. The `supervoid` entry point depends on
Supervoid Engine distributions. Use the bundled wheels for internal dependencies. A plain `pip install supervoid` from PyPI is not yet a
supported delivery method.

## Windows PowerShell

Install Git and Python 3.12 first. Run these commands after the qualified source
has been pushed to the repository. Check each command's exit status and stop
if it fails. Choose a new working directory.

```powershell
git clone https://github.com/20nanduc/supervoid.git
if ($LASTEXITCODE -ne 0) { throw "Clone failed" }
Set-Location supervoid
py -3.12 -I -B .\verify_candidate.py
if ($LASTEXITCODE -ne 0) { throw "Candidate verification failed" }
py -3.12 -m venv .venv
if ($LASTEXITCODE -ne 0) { throw "Virtual environment creation failed" }
$python = (Resolve-Path .\.venv\Scripts\python.exe).Path
$wheels = @(Get-ChildItem .\release\wheelhouse\*.whl | ForEach-Object { $_.FullName })
if ($wheels.Count -ne 8) { throw "Expected eight wheels" }
& $python -m pip install --index-url https://pypi.org/simple --only-binary=:all: $wheels
if ($LASTEXITCODE -ne 0) { throw "Package installation failed" }
& $python -m pip check
if ($LASTEXITCODE -ne 0) { throw "Dependency check failed" }
$cli = Join-Path (Split-Path $python) "supervoid.exe"
& $cli --version
if ($LASTEXITCODE -ne 0) { throw "CLI failed" }
& $cli versions
if ($LASTEXITCODE -ne 0) { throw "Version check failed" }
```

The bundled wheels are verified against the repository inventory. For a release
install, also compare the commit and wheel hashes with values obtained from
the release owner through a trusted channel. The installation downloads
third-party dependencies from PyPI. The wheel inventory alone does not establish
publisher identity.

## Test the Git source entry point

After the wheel installation, replace only the entry package from the exact
checked-out commit. The internal dependencies remain installed from the
verified wheels.

```powershell
$commit = (git rev-parse HEAD).Trim()
if ($LASTEXITCODE -ne 0) { throw "Commit lookup failed" }
& $python -m pip install --force-reinstall --no-deps "git+https://github.com/20nanduc/supervoid.git@$commit#subdirectory=packages/supervoid"
if ($LASTEXITCODE -ne 0) { throw "Git installation failed" }
& $python -m pip check
if ($LASTEXITCODE -ne 0) { throw "Dependency check failed" }
& $cli --version
if ($LASTEXITCODE -ne 0) { throw "CLI failed" }
& $cli versions
if ($LASTEXITCODE -ne 0) { throw "Version check failed" }
```

Pip may download build tools for the Git source install. Record the commit and
output for the developer walkthrough. A release tag can replace the commit after
the owner creates and verifies it. Private access, if enabled later, requires
Git credentials configured outside the URL.

## Portal and integration

Follow the [developer guide](SUPERVOID_ONBOARDING.md). Portal initialization
requires Docker Desktop with Linux containers and a separately qualified
runtime bundle and trusted SHA-256. The source checkout alone is not a ready
runtime bundle. See [portable runtime](PORTABLE_RUNTIME.md) for the build and
verification process. No independent native assessment is qualified yet.
