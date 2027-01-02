# Windows x64 workspace trial · rc21

This CPython 3.12 development build adds guided terminal setup and a revised objective card for a named
review. Keep your previous installation and history. Use a fresh environment
and a new private trial directory for rc21. Never install over your agent.

Use the [installation guide](candidate/WORKSPACE_INSTALL.md) with independently
verified installer, candidate and dependency bundle digests. The unchanged
Windows lock can reuse the verified 21-wheel rc19 dependency directory. For a
new dependency directory, run this in the rc21 folder on an approved connected
Windows machine.

```powershell
py -3.12 -I -B -m pip download --no-cache-dir --only-binary=:all: --no-deps --require-hashes -r .\windows-x64.txt -d .\dependencies
```

After installation, run `supervoid workspace doctor`. Check for version
0.2.1rc21. Follow the [compatibility guide](candidate/APPLICATION_REVIEW.md)
using a synthetic workspace. The portal shows one reviewed objective and
39 planned entries. No real application test or provider use is authorized.
The base installation excludes optional LangGraph dependencies.

Keep prior evidence and approved records intact. Code measurements have
changed. Rebuild any pending profile, approvals and plan using the matching
version in a fresh folder. Do not replay earlier grants.

## Verify the candidate

Authenticate these values through a trusted channel before using them.
The bundle digest covers the dependency wheel set. It differs from the
checksum of the Windows requirements file.

| SHA-256 input | Digest |
|---|---|
| Installer | `d7c1917e6838affc8af2a0b7d1e023b9f8fa0302f21f5475201140e127933cd0` |
| Candidate manifest | `0c945a451c3245612489911daf216040bb1a4bd691048ad4a02e63c40ec28f05` |
| Windows x64 wheels | `3cba65194d42bc87dc84d84063f05626255418f5cb5d56d5b5d9c9a7a6cf907a` |

## Find the guided command

1. Start a new local workspace from a private folder with
   `supervoid workspace init "review portal" --application-records`.
2. Enter `open` and `login` in the launcher. Sign in and create or select a project.
3. Open **Assessments**. Review the I01 card and choose **Select objective**.
4. Name your assessment and choose **Save draft and continue**.
5. In **Agent integration**, select the adapter and decide whether to share a
   temporary summary. Copy the command into a second private terminal.
6. Review the proposed mapping and gaps before continuing. The full decision
   record is available with `--format json`. Follow the
   [application review guide](candidate/APPLICATION_REVIEW.md) for the
   separate policy, plan, evidence and report sync steps.
