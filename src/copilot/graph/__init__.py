"""The investigation graph: state, evidence ledger and wiring."""

# Re-export the main pieces, so other code can write `from copilot.graph import build_graph`
# instead of importing from each file.
from copilot.graph.build import AgentNodes, build_graph
from copilot.graph.state import InvestigationState, SpecialistTask

__all__ = ["AgentNodes", "InvestigationState", "SpecialistTask", "build_graph"]
