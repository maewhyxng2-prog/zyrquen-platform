import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tool_center import execute_goal_command, get_tool_center_registry

def test_empty_goal_rejected():
    res = execute_goal_command(get_tool_center_registry(), "  ")
    assert res["ok"] is False and res["status"] == "EMPTY_GOAL"
    assert res["external_models_used"] is False

def test_thai_goal_plans_and_executes_real_steps():
    res = execute_goal_command(get_tool_center_registry(), "เช็กสถานะ git", user_role="admin")
    assert res["plan"]["selected"], "planner selected nothing"
    assert res["steps"], "no steps executed"
    assert res["execution"] is not None
    assert res["execution"]["steps"][0]["status"] in {"SUCCESS", "FAILED", "BLOCKED"}
    assert res["external_models_used"] is False

def test_unapproved_steps_are_held_not_executed():
    reg = get_tool_center_registry()
    res = execute_goal_command(reg, "เช็กสถานะ git", user_role="user", approved=False)
    held = {p["capability_id"] for p in res["plan"]["pending_approval"]}
    ran = {s["capability_id"] for s in res.get("steps", [])}
    assert not (held & ran), "approval-required capability ran without approval"
