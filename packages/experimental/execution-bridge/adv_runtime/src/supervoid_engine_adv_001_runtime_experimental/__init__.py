"""Experimental runtime registry binding. No candidate or authoritative verdict."""
from supervoid_engine import API_VERSION, CONTRACT_REVISION, Evaluation, Verdict
from supervoid_engine_adv_001 import objective

if (API_VERSION, CONTRACT_REVISION) != (1, 6):
    raise RuntimeError("Unsupported frozen core contract")

__version__ = "0.1.0"

class RuntimeExperimentalUnit:
    api_version = 1
    unit_id = "AE-SAU-001-RUNTIME-EXPERIMENTAL"
    version = __version__
    objectives = (objective(),)
    objective_ids = ("AE-OBJ-001",)

    def propose(self, context, normal_input):
        # Metadata only until a separately qualified broker and examiner exist.
        return ()

    def evaluate(self, context, scenario, evidence):
        return Evaluation(Verdict.INCONCLUSIVE, "Native evidence admission not qualified")

def entry_point():
    return RuntimeExperimentalUnit()
