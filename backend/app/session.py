"""Game sessions. Owner: Siddharth.

A Session wraps backend.app.game.world.World + Sohan's data_engine.models.detector.Detector.stream():
  every step: meters = world.step(); add expected + alerts from detector; push tick/alert over WS
  on action:  outcome = world.apply_action(); write decisions row; push outcome; broadcast console feed
  at end:     push report (with ghost score if mode == "ghost")
Until World is ready, MockSession replays fixtures so Frontend can integrate from hour 1.
"""
import asyncio
import copy
import uuid

from .fixtures import fixture


class MockSession:
    def __init__(self, night: dict, mode: str = "assisted", player: str = "Warden"):
        self.id = "S-" + uuid.uuid4().hex[:4]
        self.night, self.mode, self.player = night, mode, player
        self.step = 0
        self.paused = False

    def clock(self) -> str:
        m = (18 * 60 + self.step * 15) % (24 * 60)
        return f"{m // 60:02d}:{m % 60:02d}"

    def tick(self) -> list[dict]:
        msgs = []
        t = copy.deepcopy(fixture("ws_tick.json"))
        t.update(session_id=self.id, clock=self.clock(), step=self.step)
        msgs.append(t)
        if self.step == 8 and self.mode != "rookie":
            a = fixture("ws_alert.json"); a["clock"] = self.clock(); msgs.append(a)
        if self.step >= 48:
            r = fixture("ws_report.json"); r["session_id"] = self.id; msgs.append(r)
        self.step += 1
        return msgs

    def act(self, device_id: str, action: str) -> dict:
        o = fixture("ws_outcome.json")
        o.update(clock=self.clock(), device_id=device_id, action=action)
        return o


SESSIONS: dict[str, MockSession] = {}


def create(night: dict, mode: str, player: str):
    s = MockSession(night, mode, player)
    SESSIONS[s.id] = s
    return s
