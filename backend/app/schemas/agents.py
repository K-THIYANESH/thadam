from typing import Any, Literal
from pydantic import BaseModel, Field


class AgentResult(BaseModel):
    agent_name: str
    investigation_id: str
    status: Literal["PENDING", "RUNNING", "COMPLETED", "PARTIAL", "FAILED", "CANCELLED", "SKIPPED"]
    findings: dict[str, Any]
    evidence_ids: list[str] = Field(default_factory=list)
    input_evidence_ids: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1, description="Uncalibrated execution confidence; not a probability of truth.")
    uncertainty: str = ""
    execution_time_ms: int = Field(ge=0)
    model_version: str = "thadam-engine-v2"
    processing_timestamp: str = ""
    errors: str = ""
    recommended_next_action: str = "CORRELATE"
