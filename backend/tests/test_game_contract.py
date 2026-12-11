"""Siddharth's game contract tests: shapes Sohan's RL depends on."""
from backend.app.game import rules
from backend.app.game.world import World, list_levels, load_night


def test_level1_loads():
    n = load_night("level1")
    assert n["level_id"] == "level1" and n["events"]
    assert list_levels()[0]["level_id"] == "level1"


def test_rules_genuine_is_false_alarm_unless_left_on():
    ev = {"scenario": "genuine", "best_action": "leave_on", "ok_actions": []}
    assert rules.judge(ev, "switch_off") == "false_alarm"
    assert rules.judge(ev, "leave_on") == "fixed_right"


def test_distance_symmetric():
    w = World(load_night("level1"))
    assert w.distance("CABIN", "LAB") == w.distance("LAB", "CABIN") > 0
