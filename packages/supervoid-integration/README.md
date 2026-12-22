# ATLAS ENGINE P05A Integration 0.1.1 — Qualification HF01

> **Historical qualification record:** The owner-specific patch and
> checkpoint procedures below describe earlier development qualification.
> They are retained for provenance, not as current installation instructions.
> For the consolidated local developer workflow, see
> [Local CLI guide](../../docs/LOCAL_CLI_CANDIDATE.md) and
> [Developer guide](../../docs/DEVELOPER_GUIDE.md).
> Historical acceptance does not authorize native assessment or publication.


Corrective development candidate for P05A-DEF-001; not an accepted release.
The prior Windows 0.1.0 run failed 21/22 planner cases. The owner diagnostic
found six false FILE_CHANGED refusals in 30 unchanged synthetic files,
all associated with st_ctime_ns disagreement among stat observation views.
Original audit and diagnostic hashes are pinned in verify_defect_evidence.py.

## Owner procedure
1. Verify the new ZIP fingerprint supplied with delivery; extract into a new
   D:/ADK/patches/P05A-INTEGRATION-0.1.1-HF01 directory.
2. With the approved Python 3.12.10 environment active, execute qualify_owner.ps1.
   It verifies the original 0.1.0 install, prior failed logs, diagnostic, P04
   checkpoint and frozen packages before upgrading only integration to 0.1.1
   offline with --no-index --no-deps. P04 checkpoint is verified, never recreated.
3. Qualification requires 34 planner, 31 P04, 56 SKE and 155 base tests,
   all 276 successful with no skips; plus final artifact/evidence checks.
4. On abort preserve all logs. Do not repeat installation blindly.

No target import or execution. No production support claim. P05B remains held.
RT-P02-001 (native filesystem production gate) and RT-P05-001–008 remain tracked.
Revision 2.3 is unchanged. Original planning documentation remains applicable
except for the correction in docs/P05A_DEF_001_HF01.md.
