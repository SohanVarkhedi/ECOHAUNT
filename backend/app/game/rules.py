"""Scoring rules. Owner: Siddharth. Used by World, sessions and Sohan's RL reward. Mirrors CONTRACTS.md section 1."""
POINTS = {"fixed_right": 1.0, "partial_fix": 0.6, "false_alarm": 0.4, "missed": 0.0}
ACTIONS = ("switch_off", "set_timer", "report_maintenance", "leave_on")

TARIFF_INR_PER_KWH = 7.30      # keep in sync with backend assumptions
WATER_INR_PER_KL = 50.0
CO2_KG_PER_KWH = 0.727


def judge(event: dict | None, action: str) -> str:
    """Return the outcome for an action. event is the active night event on that device, or None."""
    if event is None:
        return "fixed_right" if action == "leave_on" else "false_alarm"
    if event["scenario"] == "genuine":
        return "fixed_right" if action == "leave_on" else "false_alarm"
    if action == event["best_action"]:
        return "fixed_right"
    if action in event.get("ok_actions", []):
        return "partial_fix"
    if action == "leave_on":
        return "missed"
    return "partial_fix"
