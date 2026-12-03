"""Live pickup desk that runs tickets through the local agent."""

import random
import threading
import time

from app import world
from app.agent import Agent
from app.harness import Harness, load_settings
from app.health import Scoreboard, grade


class Desk:
    def __init__(self, cfg=None, seed=11, tick=0.8, step_delay=0.12, window=30):
        self.cfg = load_settings() if cfg is None else cfg
        self.harness = Harness(self.cfg)
        self.agent = Agent(self.harness, emit=self._emit, step_delay=step_delay)
        self.board = Scoreboard(window=window)
        self.events = []
        self.lock = threading.Lock()
        self.rng = random.Random(seed)
        self.tick = tick
        self.paused = False
        self.stop = False
        self.n = 0
        self.last = None

    def _emit(self, event):
        with self.lock:
            event["id"] = len(self.events)
            self.events.append(event)

    def next_ticket(self):
        if self.last is not None and self.rng.random() < 0.15:
            return dict(self.last)

        self.n += 1
        kind = self.rng.choices(
            ["status", "late_fee", "missing_item"],
            [0.3, 0.35, 0.35],
        )[0]
        order_id = self.rng.choice(list(world.ORDERS))
        wrong_amount = kind != "status" and self.rng.random() < 0.30
        loop_bug = self.rng.random() < 0.08
        ticket = {
            "id": "T-{:04d}".format(self.n),
            "kind": kind,
            "order_id": order_id,
            "wrong_amount": wrong_amount,
            "loop_bug": loop_bug,
        }
        if kind != "status" and not loop_bug:
            self.last = ticket
        return ticket

    def process_one(self):
        ticket = self.next_ticket()
        order = world.ORDERS[ticket["order_id"]]
        self._emit({
            "type": "ticket",
            "ticket": ticket,
            "customer": order["customer"],
            "item": order["item"],
        })
        rec = self.agent.handle(ticket)
        rec["correct"] = grade(ticket, rec, self.cfg)
        self.board.add(rec)
        self._emit({"type": "done", **rec})
        return rec

    def run(self):
        while not self.stop:
            if not self.paused:
                self.process_one()
            time.sleep(self.tick)

    def control(self, changes):
        if not isinstance(changes, dict):
            raise ValueError("control changes must be an object")

        allowed = {
            "kill_switch": ("off", "approve_all", "read_only"),
            "verify_enabled": bool,
            "idempotency_enabled": bool,
            "stock_outage": bool,
            "stuck_detection": bool,
            "paused": bool,
        }
        for key, value in changes.items():
            if key not in allowed:
                raise ValueError("unsupported setting: {}".format(key))
            expected = allowed[key]
            if key == "kill_switch":
                valid = value in expected
            else:
                valid = type(value) is expected
            if not valid:
                raise ValueError("invalid value for {}: {!r}".format(key, value))

        for key, value in changes.items():
            if key == "paused":
                self.paused = value
            else:
                self.cfg[key] = value
        self._emit({"type": "control", "changes": dict(changes)})

    def state(self, since=0):
        with self.lock:
            events = list(self.events[since:])
        return {
            "events": events,
            "next": since + len(events),
            "paused": self.paused,
            "settings": dict(self.cfg),
            "health": self.board.state(),
            "tickets": self.n,
        }
