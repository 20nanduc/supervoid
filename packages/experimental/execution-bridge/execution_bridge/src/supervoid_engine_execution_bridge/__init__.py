"""SW1 source interface; no native worker, authority issuer or resource access."""
from supervoid_engine import API_VERSION, CONTRACT_REVISION
if (API_VERSION, CONTRACT_REVISION) != (1, 6):
    raise RuntimeError("Unsupported frozen core contract")
from .binding import FixtureBinding, InputProjection, project_input
from .boundary import DisabledExecutionBridge, DisabledSessionAdapter

__version__ = "0.1.0"
