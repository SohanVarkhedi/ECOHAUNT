"""make rl. Owner: Sohan. Tabular Q-learning "ghost warden" on Siddharth's real World.

The warden never sees where the faults are (World deliberately doesn't expose that -- see
CONTRACTS.md section 3): it only sees its own position, the clock, and the Detector's live
confidence per zone (none/review/high, from robust z + persistence + the Isolation Forest
novelty check in models/detector.py), exactly like a human player would.

State: (warden zone, bucketed severity per zone, time-of-night bucket).
Actions: walk one corridor step toward a zone ("goto_<zone>", one per zone including CABIN),
  "inspect" (look without acting), "fix" (act on the most severe device in the warden's own zone).
Reward: INR effect of a fix (positive when it genuinely avoided waste, negative for a false
  alarm/wrong call) minus a per-step walking cost while moving.

Writes data_engine/out/rl.json (contracts/fixtures/rl.json shape) and, for night seed=42,
data_engine/out/ghost_seed42.json (contracts/fixtures/ghost_level5_seed42.json shape; the
backend loads data_engine/out/ghost_{night_id}.json for any night_id, see backend/app/session.py
and backend/app/results.py).
"""
import json
import os
import random

# Each training/eval step makes a handful of single-row model predictions (GBR, Isolation
# Forest); with ~2000 training episodes x 49 steps x 7 zones x 2 metrics, that's over a
# million tiny calls, and letting sklearn/numpy spin up an OpenMP thread pool for each one
# (rather than running single-threaded) dominates the runtime. Must be set before numpy/
# sklearn are imported anywhere in the process.
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("LOKY_MAX_CPU_COUNT", "1")

import pandas as pd

from .. import MODELS, OUT
from ..models import baseline
from ..models.detector import Detector
from backend.app.game.world import World, ZONE_ORDER, random_night

ALPHA = 0.1
GAMMA = 0.97
EPS_START = 1.0
EPS_END = 0.05

TRAIN_SEEDS = range(0, 2000)
EVAL_SEEDS = range(5000, 5200)
GHOST_SEED = 42

WALK_COST_INR = 8.0           # warden's time, while moving, per 15-minute step
INSPECT_COST_INR = 1.0        # a look-but-don't-touch step still costs a little time
NOTHING_TO_FIX_PENALTY = -15.0  # "fix" called with no alert in the zone
POINTS_TO_INR = 500.0          # scales rules.POINTS (-1..1-ish) into the same units as inr_effect

METER_ZONES = [z for z in ZONE_ORDER if z != "CABIN"]
N_TIME_BUCKETS = 4
TIME_BUCKET_WIDTH = 49 / N_TIME_BUCKETS  # MAX_STEP(48) + 1 steps, 0..48

CONF_CODE = {None: 0, "review": 1, "high": 2}

# A zone's label (our own detector's, never ground_truth) -> the action a warden would try.
LABEL_ACTION = {
    "phantom_load": "switch_off",
    "empty_but_powered": "switch_off",
    "night_leak": "report_maintenance",
    "overflow": "report_maintenance",
    "drift": "report_maintenance",
    "unusual": "set_timer",
}

ACTIONS = [f"goto_{z}" for z in ZONE_ORDER] + ["inspect", "fix"]


def _time_bucket(step: int) -> int:
    return min(N_TIME_BUCKETS - 1, int(step / TIME_BUCKET_WIDTH))


def _encode_state(warden_zone: str, severity: dict, confidence: dict, step: int) -> tuple:
    return (
        warden_zone,
        tuple(CONF_CODE[confidence.get(z)] for z in METER_ZONES),
        _time_bucket(step),
    )


def _precompute_expected(night: dict, det: Detector) -> dict:
    """The baseline's "expected" prediction for a (zone, metric, step) depends only on the
    night's own schedule (day_type, hour, occupancy, scheduled, outdoor_temp_c) -- never on
    anything a warden does -- so it's the same for every policy/seed run on this same night.
    Run one throwaway World pass (no actions) to collect that schedule, then batch-predict
    every row at once (the same baseline.predict_gbr/predict used by score_frame) instead of
    one slow single-row model call per step per zone per metric."""
    probe = World(night)
    rows = []
    while True:
        try:
            t = probe.step()
        except StopIteration:
            break
        for z in t["zones"]:
            for metric, value in (("energy", z["energy_kwh"]), ("water", z["water_l"])):
                rows.append({"zone_id": z["zone_id"], "metric": metric, "hour": t["hour"],
                             "day_type": t["day_type"], "occupancy": z["occupancy"],
                             "occupied": int(z["occupancy"] > 0), "scheduled": int(bool(z["scheduled"])),
                             "value": value, "outdoor_temp_c": t["outdoor_temp_c"],
                             "clock": t["clock"], "step": t["step"]})
    df = pd.DataFrame(rows)
    if det.gbr_models:
        expected = baseline.predict_gbr(df, det.gbr_models)
        missing = [m for m in df["metric"].unique() if m not in det.gbr_models]
        if missing:
            med = baseline.predict(df, det.baseline_data)
            mask = df["metric"].isin(missing)
            expected.loc[mask] = med.loc[mask]
    else:
        expected = baseline.predict(df, det.baseline_data)
    df = df.assign(expected=expected)
    return {(r.zone_id, r.metric, r.step): r.expected for r in df.itertuples()}


class _ZoneObserver:
    """Feeds one World night's readings through Detector.stream(); tracks, per zone, the
    worst-confidence metric/label pair seen (what a human warden would read off the dashboard)."""

    def __init__(self, det: Detector, night: dict):
        self.stream = det.stream()
        self.expected = _precompute_expected(night, det)
        self.confidence: dict[str, str | None] = {z: None for z in METER_ZONES}
        self.label: dict[str, str | None] = {z: None for z in METER_ZONES}
        self.metric: dict[str, str | None] = {z: None for z in METER_ZONES}

    def observe(self, obs: dict) -> None:
        ctx = {k: obs[k] for k in ("hour", "day_type", "outdoor_temp_c")} | {"clock": obs["clock"]}
        step = obs["step"]
        for z in obs["zones"]:
            zid = z["zone_id"]
            if zid not in self.confidence:
                continue
            zctx = ctx | {"occupancy": z["occupancy"], "scheduled": z["scheduled"]}
            best_conf, best_label, best_metric = None, None, None
            for metric, value in (("energy", z["energy_kwh"]), ("water", z["water_l"])):
                expected = self.expected.get((zid, metric, step))
                r = self.stream.update(zid, metric, value, zctx, expected_override=expected)
                if CONF_CODE.get(r["confidence"], 0) > CONF_CODE.get(best_conf, 0):
                    best_conf, best_label, best_metric = r["confidence"], r["label"], metric
            self.confidence[zid] = best_conf
            self.label[zid] = best_label
            self.metric[zid] = best_metric


def _pick_device(world: World, zone_id: str, metric: str) -> str | None:
    """The zone's currently-"on" device with the largest contribution to that metric --
    a warden can see which device is running without being told which one is at fault."""
    cands = [d for d in world.devices() if d["zone_id"] == zone_id and d["on"]]
    if not cands:
        return None
    key = "kw" if metric == "energy" else "flow_lpm"
    cands = [d for d in cands if d[key] > 0] or cands
    return max(cands, key=lambda d: d[key])["device_id"]


def _step_zone(current: str, target: str) -> str:
    """One corridor step from `current` toward `target` (ZONE_ORDER is the corridor)."""
    if current == target:
        return current
    i, j = ZONE_ORDER.index(current), ZONE_ORDER.index(target)
    return ZONE_ORDER[i + (1 if j > i else -1)]


def _apply_action(world: World, action: str, warden_zone: str, obs_now: _ZoneObserver,
                   step: int, path: list, actions_log: list) -> tuple[float, str]:
    if action.startswith("goto_"):
        target = action[len("goto_"):]
        new_zone = _step_zone(warden_zone, target)
        reward = -WALK_COST_INR if new_zone != warden_zone else 0.0
        if new_zone != warden_zone:
            path.append({"step": step, "zone_id": new_zone})
        return reward, new_zone

    if action == "inspect":
        return -INSPECT_COST_INR, warden_zone

    # "fix": act on the warden's own zone
    if warden_zone not in obs_now.confidence:
        return NOTHING_TO_FIX_PENALTY, warden_zone
    conf = obs_now.confidence[warden_zone]
    if conf is None:
        return NOTHING_TO_FIX_PENALTY, warden_zone
    metric = obs_now.metric[warden_zone]
    device_id = _pick_device(world, warden_zone, metric)
    if device_id is None:
        return NOTHING_TO_FIX_PENALTY, warden_zone
    act = LABEL_ACTION.get(obs_now.label[warden_zone], "set_timer")
    outcome = world.apply_action(device_id, act)
    actions_log.append({"step": step, "device_id": device_id, "action": act})
    reward = outcome["inr_effect"] + outcome["points"] * POINTS_TO_INR
    return reward, warden_zone


def _run_episode(seed: int, det: Detector, Q: dict | None, eps: float,
                  policy: str = "q", rng: random.Random | None = None,
                  record: bool = False) -> dict:
    """policy: "q" (Q-table, eps-greedy), "random" (rookie) or "greedy" (walk to the most
    severe alert, then fix). Returns total reward, points, inr_saved, and (if record) the
    path/actions for a ghost replay file."""
    rng = rng or random.Random(seed)
    night = random_night(seed)
    world = World(night)
    obs = _ZoneObserver(det, night)
    warden_zone = "CABIN"
    path = [{"step": 0, "zone_id": warden_zone}] if record else []
    actions_log = [] if record else []
    total_reward = 0.0

    step = 0
    while True:
        try:
            t = world.step()
        except StopIteration:
            break
        step = t["step"]
        obs.observe(t)

        if policy == "random":
            action = rng.choice(ACTIONS)
        elif policy == "greedy":
            worst_zone = max(METER_ZONES, key=lambda z: CONF_CODE.get(obs.confidence.get(z), 0))
            if CONF_CODE.get(obs.confidence.get(worst_zone), 0) == 0:
                action = "inspect"
            elif warden_zone == worst_zone:
                action = "fix"
            else:
                action = f"goto_{worst_zone}"
        else:
            state = _encode_state(warden_zone, obs.confidence, obs.confidence, step)
            if Q is not None and rng.random() >= eps and state in Q:
                action = max(Q[state], key=Q[state].get)
            else:
                action = rng.choice(ACTIONS)

        state_before = _encode_state(warden_zone, obs.confidence, obs.confidence, step) if Q is not None else None
        reward, warden_zone = _apply_action(world, action, warden_zone, obs, step, path, actions_log)
        total_reward += reward

        if Q is not None and policy == "q":
            next_state = _encode_state(warden_zone, obs.confidence, obs.confidence, step)
            q_row = Q.setdefault(state_before, {a: 0.0 for a in ACTIONS})
            next_best = max(Q.setdefault(next_state, {a: 0.0 for a in ACTIONS}).values())
            q_row[action] += ALPHA * (reward + GAMMA * next_best - q_row[action])

    sc = world.score()
    result = {"reward": round(total_reward, 2), "points": sc["points"], "inr_saved": sc["inr_saved"]}
    if record:
        result["path"] = path
        result["actions"] = actions_log
    return result


def train() -> dict:
    det = Detector.load()
    Q: dict = {}
    seeds = list(TRAIN_SEEDS)
    n = len(seeds)
    learning_curve = []
    window = []
    for i, seed in enumerate(seeds):
        eps = EPS_START + (EPS_END - EPS_START) * i / max(1, n - 1)
        r = _run_episode(seed, det, Q, eps, policy="q", rng=random.Random(seed))
        window.append(r["reward"])
        if i % 1000 == 0:
            learning_curve.append({"episode": i, "avg_reward": round(sum(window) / len(window), 2)})
            window = []
    if window:
        learning_curve.append({"episode": n, "avg_reward": round(sum(window) / len(window), 2)})
    return {"Q": Q, "episodes": n, "learning_curve": learning_curve}


def evaluate(det: Detector, Q: dict) -> dict:
    results = {"q_learning": [], "random": [], "greedy_threshold": []}
    for seed in EVAL_SEEDS:
        results["q_learning"].append(_run_episode(seed, det, Q, eps=0.0, policy="q", rng=random.Random(seed)))
        results["random"].append(_run_episode(seed, det, None, eps=1.0, policy="random", rng=random.Random(seed)))
        results["greedy_threshold"].append(_run_episode(seed, det, None, eps=0.0, policy="greedy", rng=random.Random(seed)))
    baselines = []
    for policy, rows in results.items():
        baselines.append({
            "policy": policy,
            "avg_reward": round(sum(r["reward"] for r in rows) / len(rows), 2),
            "avg_inr_saved": round(sum(r["inr_saved"] for r in rows) / len(rows), 2),
            "avg_points": round(sum(r["points"] for r in rows) / len(rows), 2),
        })
    return {"baselines": baselines, "per_policy": results}


def run() -> None:
    det = Detector.load()
    trained = train()
    Q = trained["Q"]
    ev = evaluate(det, Q)

    rl_doc = {
        "algorithm": "tabular Q-learning",
        "episodes": trained["episodes"],
        "learning_curve": trained["learning_curve"],
        "baselines": [{"policy": b["policy"], "avg_reward": b["avg_reward"]} for b in ev["baselines"]],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "rl.json").write_text(json.dumps(rl_doc, indent=2))

    ghost = _run_episode(GHOST_SEED, det, Q, eps=0.0, policy="q", rng=random.Random(GHOST_SEED), record=True)
    night_id = f"seed{GHOST_SEED}"
    ghost_doc = {
        "night_id": night_id,
        "policy": "q_learning",
        "path": ghost["path"],
        "actions": ghost["actions"],
        "score": {"points": ghost["points"], "inr_saved": ghost["inr_saved"]},
    }
    (OUT / f"ghost_{night_id}.json").write_text(json.dumps(ghost_doc, indent=2))

    print(f"rl: {trained['episodes']} episodes")
    for b in ev["baselines"]:
        print(f"  {b['policy']}: avg_reward={b['avg_reward']} avg_inr_saved={b['avg_inr_saved']} "
              f"avg_points={b['avg_points']} (held-out seeds {EVAL_SEEDS.start}-{EVAL_SEEDS.stop - 1})")
    print(f"ghost_{night_id}: points={ghost['points']} inr_saved={ghost['inr_saved']}")


if __name__ == "__main__":
    run()
