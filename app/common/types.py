from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

DateStr = Annotated[str, Field(pattern=r"^(\d{4}-\d{2}-\d{2})?$")]
NumericStr = Annotated[str, Field(pattern=r"^(\d+(\.\d+)?)?$")]
AmountStr = Annotated[str, Field(pattern=r"^(\d+\.\d{2})?$")]


class RuntimeModel(BaseModel):
    """Base model with permissive config for runtime payloads."""

    model_config = ConfigDict(arbitrary_types_allowed=True, extra="forbid", frozen=True)


class AgentStatus(str, Enum):
    working = "working"
    awaiting_input = "awaiting_input"
    completed = "completed"
    error = "error"
    await_confirm = "await_confirm"


class AgentResponse(RuntimeModel):
    status: Literal["awaiting_input", "completed", "error", "await_confirm"]
    message: str


class AgentStreamEvent(RuntimeModel):
    status: AgentStatus
    content: str

    def to_event_dict(self) -> dict[str, str]:
        return {
            "status": self.status.value,
            "content": self.content,
        }


class RuntimeSkillHeader(RuntimeModel):
    name: str
    description: str


class RuntimeSkillDescriptor(RuntimeModel):
    header: RuntimeSkillHeader
    skill_name: str
    layer: Literal["supervisor_local", "shared", "proposal_local", "changer_local"]
    skill_dir: Path
    skill_md_path: Path
    reference_paths: list[Path] = Field(default_factory=list)


class RuntimeSkillDetail(RuntimeModel):
    descriptor: RuntimeSkillDescriptor
    body_markdown: str
    references: dict[str, str] = Field(default_factory=dict)


class CaseContext(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    fields: dict[str, str] = Field(default_factory=dict)


class DispatchPlan(RuntimeModel):
    # UPDATE: add new agent names here when adding agents
    target_agent_name: Literal["proposal", "changer"]
    reason_for_dispatch: str
    normalized_user_request: str
    context_id: str
    case_context: CaseContext | None = None
