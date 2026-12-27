"""The early warning maths, false alarms and failure drills."""
import pytest

from backend import app, rules
from backend.storage import MemoryStore
from tests.helpers import World


def test_worked_example():
    """27 C rising 0.5 C a minute reaches 32 C in 10 minutes."""
    temps = [27 - 0.25 * i for i in range(5, -1, -1)]
    assert rules.minutes_to_limit(temps) == pytest.approx(10)


def test_steady_and_cooling_racks_have_no_prediction():
    assert rules.minutes_to_limit([25.0] * 6) is None
    assert rules.minutes_to_limit([30, 29, 28, 27, 26, 25]) is None


def test_one_spike_is_not_a_warning():
    assert rules.rack_level([24.0] * 6 + [28.0]) == "ok"


def test_at_the_limit_is_critical():
    assert rules.rack_level([32.0]) == "critical"


def test_no_false_alarms_in_a_normal_day():
    world = World()              # outbox in memory, because a day is 11,520 batches
    world.run(24 * 60)
    assert sum(len(world.stored_windows(h)) for h in "ABCD") == 4 * 2880
    assert [e for h in "ABCD" for e in world.store.newest(h, "E#", 1000)] == []


def test_cooling_drill_warns_before_the_limit_and_recovers(tmp_path):
    world = World(tmp_path)
    world.run(5)
    app.start_drill(world.store, "B", "cooling", 600, world.now)
    world.run(20)
    warned, critical = world.events("B", "warning")[0]["time"], world.events("B", "critical")[0]["time"]
    assert warned < critical
    app.repair(world.store, "B", world.now)
    world.run(30)
    drill = world.store.newest("B", "D#", 1)[0]
    assert drill["started"] < drill["detected"] < drill["repaired"] < drill["recovered"]
    assert world.events("A", "warning") == []


def test_power_drill(tmp_path):
    world = World(tmp_path)
    world.run(5)
    app.start_drill(world.store, "C", "power", 600, world.now)
    world.run(3)
    assert app.building(world.store, world.now)["halls"]["C"]["status"]["feed_a_lost"]
    app.repair(world.store, "C", world.now)
    world.run(3)
    drill = world.store.newest("C", "D#", 1)[0]
    assert drill["detected"] - drill["started"] == 30 and drill["recovered"]


def test_network_drill(tmp_path):
    world = World(tmp_path)
    world.run(5)
    app.start_drill(world.store, "D", "network", 300, world.now)
    world.run(4)
    assert app.building(world.store, world.now)["halls"]["D"]["state"] == "offline"
    world.run(6)
    drill = world.store.newest("D", "D#", 1)[0]
    assert drill["detected"] - drill["started"] == 75
    assert drill["recovered"] - drill["started"] == 300
    assert len(world.stored_windows("D")) == 30


def test_drill_command_is_repeated_if_the_answer_was_lost(tmp_path):
    world = World(tmp_path, halls="A")
    world.run(2)
    app.start_drill(world.store, "A", "cooling", 600, world.now)
    real = world.gateways[0].send
    world.gateways[0].send = lambda body: (real(body), (0, {}))[1]
    world.run(1)
    assert not world.halls[0].cooling_failed
    world.gateways[0].send = real
    world.run(1)
    assert world.halls[0].cooling_failed


def test_only_one_drill_per_hall():
    store = MemoryStore()
    app.start_drill(store, "A", "cooling", 300, 0)
    with pytest.raises(app.Refused):
        app.start_drill(store, "A", "power", 300, 1)
