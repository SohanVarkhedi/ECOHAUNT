"""Tests for analytics.montecarlo. Owner: Sohan."""
from data_engine.analytics import montecarlo


def test_savings_range_same_seed_same_output():
    anomaly = {"metric": "energy", "actual": 1.0, "expected": 0.1, "label": "phantom_load"}
    a = montecarlo.savings_range(anomaly, n=500, seed=7)
    b = montecarlo.savings_range(anomaly, n=500, seed=7)
    assert a == b


def test_savings_range_different_seed_different_output():
    anomaly = {"metric": "energy", "actual": 1.0, "expected": 0.1, "label": "phantom_load"}
    a = montecarlo.savings_range(anomaly, n=500, seed=7)
    b = montecarlo.savings_range(anomaly, n=500, seed=8)
    assert a != b


def test_savings_range_percentiles_ordered():
    anomaly = {"metric": "water", "actual": 115, "expected": 12, "label": "night_leak"}
    r = montecarlo.savings_range(anomaly, n=2000, seed=42)
    for key in ("kwh", "l", "inr"):
        assert r[key]["p10"] <= r[key]["p50"] <= r[key]["p90"]
    assert r["kind"] == "estimated"


def test_simulate_semesters_same_seed_same_output():
    a = montecarlo.simulate_semesters(n=200, seed=42)
    b = montecarlo.simulate_semesters(n=200, seed=42)
    assert a == b


def test_simulate_semesters_percentiles_ordered():
    result = montecarlo.simulate_semesters(n=500, seed=42)
    assert result["runs"] == 500
    for policy in result["policies"]:
        inr = policy["inr"]
        assert inr["p10"] <= inr["p50"] <= inr["p90"]
    assert 0.0 <= result["p_ai_beats_status_quo"] <= 1.0
