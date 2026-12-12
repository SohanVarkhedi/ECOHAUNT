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
import sys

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

from .. import ARTIFACTS, MODELS, OUT
from ..models import baseline, robust
from ..models import detector as detector_mod
from ..models import iforest as iforest_mod
from ..models.detector import Detector
from backend.app.game.world import World, ZONE_ORDER, random_night

ALPHA = 0.1
GAMMA = 0.97
EPS_START = 1.0
EPS_END = 0.05

TRAIN_SEEDS = range(0, 2000)
EVAL_SEEDS = range(5000, 5200)
GHOST_SEED = 42

MAX_EPISODES = 30000
LOG_EVERY = 100
CONVERGENCE_WINDOW = 500   # rolling mean over this many episodes
CONVERGENCE_SPAN = 2000    # ...must change by <1% across this many episodes to call it converged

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


def _probe_night(night: dict) -> pd.DataFrame:
    """One throwaway, action-free World pass over a whole night. physics.zone_reading always
    draws exactly 2 random numbers per zone per step regardless of any device's on/off state
    (see data_engine/physics.py), so this probe's rng stream -- and therefore every reading it
    records -- is identical to a real, acted-on run of the same night right up until a reading
    actually diverges because one of its own devices got switched off/timered/ticketed. That's
    what lets a whole night's "nothing is ever fixed" trace be computed once and reused."""
    probe = World(night)
    rows = []
    while True:
        try:
            t = probe.step()
        except StopIteration:
            break
        # A synthetic but chronologically-sortable ISO "ts" (date rolls from 01 to 02 at
        # midnight): make_features()/_minute_of_hour() needs ts's last two characters to be
        # real minutes (it prefers ts over clock), and _process_group needs ts to sort a
        # whole 18:00->06:00 night in the right order, which bare "HH:MM" strings can't do
        # across the midnight boundary.
        day = "01" if t["hour"] >= 18 else "02"
        ts = f"2026-01-{day}T{t['clock']}"
        for z in t["zones"]:
            for metric, value in (("energy", z["energy_kwh"]), ("water", z["water_l"])):
                rows.append({"zone_id": z["zone_id"], "metric": metric, "hour": t["hour"],
                             "day_type": t["day_type"], "occupancy": z["occupancy"],
                             "occupied": int(z["occupancy"] > 0), "scheduled": int(bool(z["scheduled"])),
                             "value": value, "outdoor_temp_c": t["outdoor_temp_c"],
                             "clock": t["clock"], "step": t["step"], "ts": ts})
    return pd.DataFrame(rows)


def _score_night(df: pd.DataFrame, det: Detector) -> pd.DataFrame:
    """The same scoring Detector.score_frame() does -- GBR baseline, robust z + persistence,
    Isolation Forest novelty check -- batched over a whole night's rows at once, minus the
    cross-night CUSUM/drift overlay (Detector.stream() never applies that within one game
    night either; see detector.py's class docstring). Reuses score_frame's own helper
    functions so this is the same scoring, just not called one row at a time."""
    out = df.copy()
    if det.gbr_models:
        expected = baseline.predict_gbr(out, det.gbr_models)
        missing = [m for m in out["metric"].unique() if m not in det.gbr_models]
        if missing:
            med = baseline.predict(out, det.baseline_data)
            mask = out["metric"].isin(missing)
            expected.loc[mask] = med.loc[mask]
    else:
        expected = baseline.predict(out, det.baseline_data)
    out["expected"] = expected
    out["residual"] = out["value"] - out["expected"]
    out["robust_z"] = robust.compute_z(out, det.robust_rows)
    out["z_flag"] = out["robust_z"] > detector_mod.Z_THRESHOLD
    out["active"] = baseline.active_col(out)

    parts = [detector_mod._process_group(sub) for _, sub in out.groupby(["zone_id", "metric"], sort=False)]
    out = pd.concat(parts).sort_index()

    if det.iforest_models:
        iforest_flag, iforest_score = iforest_mod.score(out, det.iforest_models, det.robust_rows)
    else:
        iforest_flag = pd.Series(False, index=out.index)
    out["iforest_flag"] = iforest_flag
    out.loc[~out["flag"], "iforest_flag"] = False

    out["confidence"] = [detector_mod._confidence(f, i) for f, i in zip(out["flag"], out["iforest_flag"])]
    out["label"] = [
        detector_mod._label(f, m, occ, sch, h, v, e, r, det.typical_occupied.get((z, m)))
        for f, m, occ, sch, h, v, e, r, z in zip(
            out["flag"], out["metric"], out["occupancy"], out["scheduled"],
            out["hour"], out["value"], out["expected"], out["_run"], out["zone_id"])
    ]
    return out


class _ZoneObserver:
    """Tracks, per zone, the worst-confidence metric/label pair seen so far (what a human
    warden would read off the dashboard): read from a once-per-night batch scoring pass for
    any (zone, metric) the warden hasn't touched yet, and live (Detector.stream(), one row at
    a time, correct for any actual post-fix reading) for any it has."""

    def __init__(self, det: Detector, night: dict):
        self.det = det
        self.stream = det.stream()
        base_df = _probe_night(night)
        base_scored = _score_night(base_df, det)
        self.expected = {(r.zone_id, r.metric, r.step): r.expected for r in base_scored.itertuples()}
        self.base = {(r.zone_id, r.metric, r.step): (r.confidence, r.label) for r in base_scored.itertuples()}
        self.mitigated: set[tuple[str, str]] = set()
        self.confidence: dict[str, str | None] = {z: None for z in METER_ZONES}
        self.label: dict[str, str | None] = {z: None for z in METER_ZONES}
        self.metric: dict[str, str | None] = {z: None for z in METER_ZONES}

    def mark_mitigated(self, zone_id: str, metric: str) -> None:
        """A fix was applied to this zone/metric: its future readings diverge from the
        action-free probe trace, so score it live (Detector.stream()) from here on."""
        self.mitigated.add((zone_id, metric))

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
                if (zid, metric) in self.mitigated:
                    expected = self.expected.get((zid, metric, step))
                    r = self.stream.update(zid, metric, value, zctx, expected_override=expected)
                    conf, label = r["confidence"], r["label"]
                else:
                    conf, label = self.base.get((zid, metric, step), (None, None))
                if CONF_CODE.get(conf, 0) > CONF_CODE.get(best_conf, 0):
                    best_conf, best_label, best_metric = conf, label, metric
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
    # World.apply_action mitigates the *whole event* the device belongs to (all its
    # device_ids), and an event's devices can span both metrics of a zone (e.g. PUMP's
    # overflow event is ["PUMP-PUMP-1" (energy), "PUMP-TANK-1" (water)]) -- fixing one metric's
    # device can silently zero the other metric's reading too. Mark both metrics of this zone
    # mitigated, not just the one the fix targeted, or the untouched metric keeps reading the
    # stale action-free probe trace after the real reading has already changed underneath it.
    obs_now.mark_mitigated(warden_zone, "energy")
    obs_now.mark_mitigated(warden_zone, "water")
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
    """Trains on TRAIN_SEEDS (0-1999), cycling back through them if more episodes are needed,
    up to MAX_EPISODES. Stops early once the rolling CONVERGENCE_WINDOW-episode mean reward has
    moved by less than 1% over the last CONVERGENCE_SPAN episodes -- genuine convergence, not a
    fixed episode count. epsilon still decays over the full MAX_EPISODES schedule regardless of
    where training actually stops, so an early stop doesn't get a higher epsilon than intended
    for that point in training."""
    det = Detector.load()
    Q: dict = {}
    seeds = list(TRAIN_SEEDS)
    n_seeds = len(seeds)
    reward_history: list[float] = []
    rolling_means: list[float] = []
    learning_curve = []
    converged_at = None

    for i in range(MAX_EPISODES):
        seed = seeds[i % n_seeds]
        eps = EPS_START + (EPS_END - EPS_START) * i / (MAX_EPISODES - 1)
        r = _run_episode(seed, det, Q, eps, policy="q", rng=random.Random(seed * 1_000_003 + i))
        reward_history.append(r["reward"])
        ep = i + 1

        if ep % LOG_EVERY == 0:
            window = reward_history[-LOG_EVERY:]
            learning_curve.append({"episode": ep, "avg_reward": round(sum(window) / len(window), 2)})

        if ep >= CONVERGENCE_WINDOW:
            rolling_means.append(sum(reward_history[-CONVERGENCE_WINDOW:]) / CONVERGENCE_WINDOW)
            if len(rolling_means) > CONVERGENCE_SPAN:
                prev, curr = rolling_means[-CONVERGENCE_SPAN - 1], rolling_means[-1]
                denom = abs(prev) if abs(prev) > 1e-9 else 1.0
                if abs(curr - prev) / denom < 0.01:
                    converged_at = ep
                    break

    episodes = converged_at or MAX_EPISODES
    return {"Q": Q, "episodes": episodes, "learning_curve": learning_curve, "converged": converged_at is not None}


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


def save_qtable(Q: dict, path) -> None:
    """Q's keys are (warden_zone, severities-tuple, time_bucket) tuples -- not valid JSON
    object keys -- so store it as a list of [state-as-list, {action: value}] pairs instead."""
    rows = [{"state": [zone, list(sev), bucket], "values": values}
            for (zone, sev, bucket), values in Q.items()]
    path.write_text(json.dumps(rows))


def load_qtable(path) -> dict:
    rows = json.loads(path.read_text())
    return {(r["state"][0], tuple(r["state"][1]), r["state"][2]): r["values"] for r in rows}


def run() -> None:
    """--from-artifacts: skip training/evaluation entirely and copy the pre-computed
    rl.json/ghost_seed42.json/Q-table from the tracked data_engine/artifacts/ folder into
    data_engine/out/ (seconds, not the ~70-80 minutes a full convergence run takes).
    --eval-only: re-run evaluate() against the already-trained Q-table in
    data_engine/artifacts/rl_qtable.json on the held-out EVAL_SEEDS, with no retraining, and
    refresh rl.json's baselines with whatever evaluate() now computes (e.g. avg_inr_saved/
    avg_points added after the Q-table was last trained)."""
    OUT.mkdir(parents=True, exist_ok=True)
    if "--from-artifacts" in sys.argv:
        for name in ("rl.json", f"ghost_seed{GHOST_SEED}.json", "rl_qtable.json"):
            src = ARTIFACTS / name
            if src.exists():
                (OUT / name).write_text(src.read_text())
        print(f"rl: copied cached rl.json, ghost_seed{GHOST_SEED}.json and rl_qtable.json "
              f"from {ARTIFACTS} into {OUT} (no training).")
        return

    if "--eval-only" in sys.argv:
        det = Detector.load()
        Q = load_qtable(ARTIFACTS / "rl_qtable.json")
        ev = evaluate(det, Q)
        prior = json.loads((ARTIFACTS / "rl.json").read_text())
        rl_doc = {
            "algorithm": prior.get("algorithm", "tabular Q-learning"),
            "episodes": prior.get("episodes"),
            "learning_curve": prior.get("learning_curve", []),
            "baselines": ev["baselines"],
        }
        (OUT / "rl.json").write_text(json.dumps(rl_doc, indent=2))
        (ARTIFACTS / "rl.json").write_text(json.dumps(rl_doc, indent=2))
        print(f"rl: re-evaluated held-out seeds {EVAL_SEEDS.start}-{EVAL_SEEDS.stop - 1} against "
              f"the saved Q-table (no retraining).")
        for b in ev["baselines"]:
            print(f"  {b['policy']}: avg_reward={b['avg_reward']} avg_inr_saved={b['avg_inr_saved']} "
                  f"avg_points={b['avg_points']}")
        return

    det = Detector.load()
    trained = train()
    Q = trained["Q"]
    ev = evaluate(det, Q)

    rl_doc = {
        "algorithm": "tabular Q-learning",
        "episodes": trained["episodes"],
        "learning_curve": trained["learning_curve"],
        "baselines": ev["baselines"],
    }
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
    save_qtable(Q, OUT / "rl_qtable.json")

    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    for name in ("rl.json", f"ghost_{night_id}.json", "rl_qtable.json"):
        (ARTIFACTS / name).write_text((OUT / name).read_text())

    status = "converged" if trained["converged"] else "hit MAX_EPISODES without converging"
    print(f"rl: {trained['episodes']} episodes ({status})")
    for b in ev["baselines"]:
        print(f"  {b['policy']}: avg_reward={b['avg_reward']} avg_inr_saved={b['avg_inr_saved']} "
              f"avg_points={b['avg_points']} (held-out seeds {EVAL_SEEDS.start}-{EVAL_SEEDS.stop - 1})")
    print(f"ghost_{night_id}: points={ghost['points']} inr_saved={ghost['inr_saved']}")
    print(f"saved rl.json, ghost_{night_id}.json and rl_qtable.json into {ARTIFACTS}")


if __name__ == "__main__":
    run()
