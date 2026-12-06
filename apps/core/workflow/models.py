from dataclasses import dataclass, asdict

class ApprovalViolationError(Exception):
    pass

@dataclass
class WorkflowStepSpec:
    step_key: str
    handler_key: str
    description: str
    tier: str
    action_type: str = "default_action"

    def to_dict(self):
        return asdict(self)
