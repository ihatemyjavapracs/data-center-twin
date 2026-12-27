"""A pretend clock and a pretend network, so hours of running take seconds to test."""
import json

from backend import app
from backend.storage import MemoryStore
from simulator.gateway import Gateway
from simulator.model import Hall
from simulator.run import run

START = 1_800_000_000        # a round 30-second mark


class World:
    """The whole system in one process: simulator, gateways and backend."""

    def __init__(self, tmp_path=None, halls="ABCD", seed=0, store=None):
        self.now = START
        self.store = store or MemoryStore()
        self.network_up = True
        self.sent = []                       # every window that left a gateway, in order
        self.halls = [Hall(h, seed, hour=self.hour(START)) for h in halls]
        database = tmp_path / "outbox.db" if tmp_path else ":memory:"
        self.gateways = [Gateway(h, self.sender(h), database) for h in halls]

    @staticmethod
    def hour(now):
        return now / 3600 % 24

    def sender(self, hall):
        def send(body):
            if not self.network_up:
                return 0, {}
            batch = json.loads(body)
            self.sent.append((hall, batch["window"]))
            try:
                return 200, app.ingest(self.store, hall, batch, self.now)
            except app.Refused as refused:
                return refused.status, {}
        return send

    def sleep(self, seconds):
        self.now += seconds

    def run(self, minutes, last=False):
        import simulator.run as module
        module.hour_of_day, original = self.hour, module.hour_of_day
        try:
            run(self.halls, self.gateways, minutes * 2, lambda: self.now, self.sleep, lambda text: None, ends=last)
        finally:
            module.hour_of_day = original

    def stored_windows(self, hall):
        return [s["window"] for s in self.store.newest(hall, "T#", 10 ** 6)]

    def events(self, hall, text):
        return [e for e in self.store.newest(hall, "E#", 10 ** 6) if e["text"] == text]


def batch(hall="A", window=START, temp=24.0, waiting=0):
    return {"hall": hall, "window": window, "waiting": waiting,
            "readings": [[[temp, 5.0, 50.0, 2.5] for _ in range(50)] for _ in range(3)]}
