"""Chat command bridge: natural-language goal -> plan -> real execution."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .orchestrator import execute_orchestrated_plan

MAX_COMMAND_STEPS = 5

def execute_goal_command(registry: Any, goal: str, *, conn: Any = None, data_dir: Path | None = None, user_id: str = 'system', user_role: str = 'user', shared_input: dict[str, Any] | None = None, max_steps: int = MAX_COMMAND_STEPS) -> dict[str, Any]:
    goal = str(goal or "").strip()
    if not goal:
        return {"ok": False, "status": "EMPTY_GOAL", "error": "goal is required.", "external_models_used": False}

    plan = registry.compose_for_goal(goal, user_role=user_role, conn=conn)
    selected = plan.get("selected_capabilities") or []
    executable: list[dict[str, Any]] = []
    pending_approval: list[dict[str, Any]] = []
    blocked: list[dict[str, Any]] = []
    base_input = dict(shared_input or {})

    for cap in selected:
        perm = cap.get("permission") or {}
        entry = {"capability_id": cap.get("capability_id"), "name": cap.get("name"), "toolkit_id": cap.get("toolkit_id")}
        if not perm.get("allowed", False):
            blocked.append({**entry, "reason": perm.get("reason")})
        elif perm.get("requires_approval"):
            if conn is None:
                blocked.append({**entry, "reason": "Approval storage is unavailable; no invocation was created."})
                continue
            pending_result = registry.execute(str(cap.get("capability_id") or ""), {**base_input, "goal": goal}, user_id=user_id, user_role=user_role, conn=conn, data_dir=data_dir, force_pending_approval=True)
            invocation_id = pending_result.get("invocation_id")
            if pending_result.get("status") == "PENDING_APPROVAL" and invocation_id:
                pending_approval.append({**entry, "invocation_id": str(invocation_id)})
            else:
                blocked.append({**entry, "reason": pending_result.get("error") or pending_result.get("summary") or "Could not persist the approval request."})
        else:
            executable.append(cap)

    steps: list[dict[str, Any]] = []
    for i, cap in enumerate(executable[:max(1, min(max_steps, MAX_COMMAND_STEPS))]):
        steps.append({"step_id": f"s{i + 1}", "capability_id": cap["capability_id"], "input": {**base_input, "goal": goal}, "depends_on": [f"s{i}"] if i else []})

    summary = {"selected": [c.get("capability_id") for c in selected], "pending_approval": pending_approval, "blocked": blocked}
    if not steps:
        status = "NEEDS_APPROVAL" if pending_approval else "NO_CAPABILITY"
        return {"ok": bool(pending_approval), "status": status, "goal": goal, "plan": summary, "execution": None, "external_models_used": False}

    execution = execute_orchestrated_plan(registry, goal, steps, conn=conn, data_dir=data_dir, user_id=user_id, user_role=user_role, enable_parallel=False)
    status = "NEEDS_APPROVAL" if pending_approval and execution.get("ok") else execution.get("status")
    return {"ok": bool(execution.get("ok")), "status": status, "delivery_verdict": execution.get("delivery_verdict"), "goal": goal, "plan": summary, "steps": [{"step_id": s["step_id"], "capability_id": s["capability_id"]} for s in steps], "execution": execution, "external_models_used": False}
