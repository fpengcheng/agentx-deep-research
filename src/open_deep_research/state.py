"""Graph state definitions and data structures for the Deep Research agent."""

import operator
from typing import Annotated

from langchain_core.messages import MessageLikeRepresentation
from langgraph.graph import MessagesState
from pydantic import BaseModel, Field
from typing_extensions import TypedDict


###################
# Structured Outputs
###################
class ConductResearch(BaseModel):
    """Call this tool to conduct research on a specific topic."""
    research_topic: str = Field(
        description="The topic to research. Should be a single topic, and should be described in high detail (at least a paragraph).",
    )

class ResearchComplete(BaseModel):
    """Call this tool to indicate that the research is complete."""

class Summary(BaseModel):
    """Research summary with key findings."""
    
    summary: str
    key_excerpts: str

class ClarifyWithUser(BaseModel):
    """Model for user clarification requests."""
    
    need_clarification: bool = Field(
        description="Whether the user needs to be asked a clarifying question.",
    )
    question: str = Field(
        description="A question to ask the user to clarify the report scope",
    )
    verification: str = Field(
        description="Verify message that we will start research after the user has provided the necessary information.",
    )

class ResearchQuestion(BaseModel):
    """Research question and brief for guiding research."""
    
    research_brief: str = Field(
        description="A research question that will be used to guide the research.",
    )


###################
# State Definitions
###################

def override_reducer(current_value, new_value):
    """Reducer function that allows overriding values in state."""
    if isinstance(new_value, dict) and new_value.get("type") == "override":
        return new_value.get("value", new_value)
    else:
        return operator.add(current_value, new_value)
    
class AgentInputState(MessagesState):
    """InputState is only 'messages'."""

class AgentState(MessagesState):
    """Main agent state containing messages and research data."""
    
    supervisor_messages: Annotated[list[MessageLikeRepresentation], override_reducer]
    research_brief: str | None
    raw_notes: Annotated[list[str], override_reducer] = []
    notes: Annotated[list[str], override_reducer] = []
    dag_enabled: bool | None = None
    dag_plan: dict | None = None
    dag_task_outputs: dict | None = None
    dag_execution_summary: dict | None = None
    dag_final_context: str | None = None
    coverage_plan: dict | None = None
    coverage_trace: dict | None = None
    gap_repair_summary: dict | None = None
    synthesis_trace: dict | None = None
    synthesis_findings: list[dict] | None = None
    final_report_coverage_map: dict | None = None
    coverage_evidence_pack: list[dict] | None = None
    writer_trace: dict | None = None
    provider_health_trace: list[dict] | None = None
    provider_error_trace: list[dict] | None = None
    fallback_trace: list[dict] | None = None
    budget_trace: dict | None = None
    evidence_canonicalization_trace: list[dict] | None = None
    contradiction_memory_trace: list[dict] | None = None
    run_manifest: dict | None = None
    retrieval_trace: list[dict] | None = None
    compression_trace: list[dict] | None = None
    evidence_summary: dict | None = None
    dynamic_dag_trace: dict | None = None
    dynamic_events: list[dict] | None = None
    dag_revision_history: list[dict] | None = None
    dynamic_task_plan: dict | None = None
    evidence_gap_notes: list[dict] | None = None
    insight_plan: dict | None = None
    insight_cards: list[dict] | None = None
    insight_card_check_trace: dict | None = None
    writer_argument_input: dict | None = None
    race_insight_preflight: dict | None = None
    writer_revision_trace: dict | None = None
    final_report_input_notes: list[str] | None = None
    final_report_input_findings: str | None = None
    final_report_used_dag_context: bool | None = None
    final_report_input_source: str | None = None
    red_blue_audit: dict | None = None
    red_blue_audit_path: str | None = None
    red_blue_before_report_path: str | None = None
    red_blue_after_report_path: str | None = None
    red_blue_artifact_dir: str | None = None
    final_report: str

class SupervisorState(TypedDict):
    """State for the supervisor that manages research tasks."""
    
    supervisor_messages: Annotated[list[MessageLikeRepresentation], override_reducer]
    research_brief: str
    notes: Annotated[list[str], override_reducer] = []
    research_iterations: int = 0
    raw_notes: Annotated[list[str], override_reducer] = []
    dag_enabled: bool | None
    dag_plan: dict | None
    dag_task_outputs: dict | None
    dag_execution_summary: dict | None
    dag_final_context: str | None
    coverage_plan: dict | None
    coverage_trace: dict | None
    gap_repair_summary: dict | None
    synthesis_trace: dict | None
    synthesis_findings: list[dict] | None
    final_report_coverage_map: dict | None
    coverage_evidence_pack: list[dict] | None
    writer_trace: dict | None
    provider_health_trace: list[dict] | None
    provider_error_trace: list[dict] | None
    fallback_trace: list[dict] | None
    budget_trace: dict | None
    evidence_canonicalization_trace: list[dict] | None
    contradiction_memory_trace: list[dict] | None
    run_manifest: dict | None
    retrieval_trace: list[dict] | None
    compression_trace: list[dict] | None
    evidence_summary: dict | None
    dynamic_dag_trace: dict | None
    dynamic_events: list[dict] | None
    dag_revision_history: list[dict] | None
    dynamic_task_plan: dict | None
    evidence_gap_notes: list[dict] | None
    insight_plan: dict | None
    insight_cards: list[dict] | None
    insight_card_check_trace: dict | None
    writer_argument_input: dict | None

class ResearcherState(TypedDict):
    """State for individual researchers conducting research."""
    
    researcher_messages: Annotated[list[MessageLikeRepresentation], operator.add]
    tool_call_iterations: int = 0
    research_topic: str
    compressed_research: str
    raw_notes: Annotated[list[str], override_reducer] = []

class ResearcherOutputState(BaseModel):
    """Output state from individual researchers."""
    
    compressed_research: str
    raw_notes: Annotated[list[str], override_reducer] = []
