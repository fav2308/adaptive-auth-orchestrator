"""Decision returned for an authentication event (FR-4)."""

from uuid import UUID

from pydantic import BaseModel, model_validator

from orchestrator.domain.enums import AssuranceLevel, FactorType, Outcome
from orchestrator.domain.primitives import FROZEN, ReasonCode, VersionLabel


class Decision(BaseModel):
    model_config = FROZEN

    event_id: UUID
    outcome: Outcome
    required_assurance: AssuranceLevel
    selected_factor: FactorType | None = None
    policy_version: VersionLabel
    reason_codes: tuple[ReasonCode, ...] = ()

    @model_validator(mode="after")
    def _factor_consistency(self) -> "Decision":
        if self.outcome is Outcome.STEP_UP:
            if self.selected_factor is None:
                msg = "step_up requires a selected_factor"
                raise ValueError(msg)
            if self.required_assurance is AssuranceLevel.NONE:
                msg = "step_up requires an assurance level above NONE"
                raise ValueError(msg)
        elif self.selected_factor is not None:
            msg = f"selected_factor is only valid for step_up, not {self.outcome}"
            raise ValueError(msg)
        return self
