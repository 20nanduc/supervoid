# Windows x64 external trial

This is the private CPython 3.12 development candidate built from cb9f20ff0c095e5222d9d9bb1ead41a12108f64d. Windows validation is in progress. Use the candidate subdirectory here. The older release/wheelhouse belongs to a different installer.

From this directory, download the pinned dependencies on an approved connected Windows machine using a fresh destination.

```powershell
py -3.12 -I -B -m pip download --only-binary=:all: --no-deps --require-hashes -r .\windows-x64.txt -d .\dependencies
```

Keep dependencies beside candidate and outside version control. Follow [the installation guide](candidate/WORKSPACE_INSTALL.md) with independently obtained installer, candidate and dependency inventory digests. Stop after workspace doctor for the initial installation check. The base installation excludes optional LangGraph dependencies. It grants no application execution permission.
