"""Duplicate, late, out-of-order, lost and broken readings."""
import pytest

from backend import app
from backend.storage import MemoryStore
from tests.helpers import START, World, batch


def test_same_batch_twice_is_stored_once():
    store = MemoryStore()
    first = app.ingest(store, "A", batch(), START + 30)
    second = app.ingest(store, "A", batch(), START + 31)
    assert (first["duplicate"], second["duplicate"]) == (False, True)
    assert len(store.newest("A", "T#", 100)) == 1 and len(store.raw) == 1


def test_out_of_order_batches_are_read_back_in_time_order():
    store = MemoryStore()
    windows = [START + 30 * i for i in (3, 0, 2, 1)]
    for window in windows:
        app.ingest(store, "A", batch(window=window), START + 200)
    assert [s["window"] for s in store.newest("A", "T#", 100)] == sorted(windows)


def test_late_hot_batch_is_stored_but_raises_no_alarm():
    store = MemoryStore()
    app.ingest(store, "A", batch(temp=40.0), START + 3600)
    assert len(store.newest("A", "T#", 100)) == 1
    assert store.newest("A", "E#", 100) == []


def test_network_loss_loses_nothing_and_sends_in_order(tmp_path):
    world = World(tmp_path)
    world.run(5)
    world.network_up = False
    world.run(20)
    assert sum(g.count("waiting") for g in world.gateways) == 4 * 40
    world.network_up = True
    world.run(5)
    for gateway in world.gateways:
        windows = world.stored_windows(gateway.hall)
        assert len(windows) == 60 and gateway.count("waiting") == 0
        assert windows == [windows[0] + 30 * i for i in range(60)]                  # no gaps
        assert [w for h, w in world.sent if h == gateway.hall] == windows           # sent in order


def test_lost_answer_means_resend_not_double_count(tmp_path):
    """The data is stored but the "stored" answer never arrives."""
    world = World(tmp_path, halls="A")
    real, calls = world.gateways[0].send, []

    def loses_every_third_answer(body):
        answer = real(body)
        calls.append(body)
        return (0, {}) if len(calls) % 3 == 0 else answer
    world.gateways[0].send = loses_every_third_answer
    world.run(10)
    world.gateways[0].send = real
    world.gateways[0].send_waiting(world.now)
    assert len(world.sent) > 20 and len(world.stored_windows("A")) == 20


def test_waiting_batches_survive_a_crash(tmp_path):
    world = World(tmp_path, halls="A")
    world.network_up = False
    world.run(5)
    world.gateways[0].db.close()
    restarted = World(tmp_path, halls="A", store=world.store)
    restarted.now = world.now
    restarted.gateways[0].send_waiting(restarted.now)
    assert len(restarted.stored_windows("A")) == 10


def test_a_broken_batch_is_set_aside_and_does_not_block_others(tmp_path):
    world = World(tmp_path, halls="A")
    world.gateways[0].save(START - 30, [["nonsense"]])
    world.run(2)
    assert world.gateways[0].count("refused") == 1 and world.gateways[0].count("stored") == 4


def test_a_hall_cannot_write_as_another_hall():
    with pytest.raises(app.Refused) as refused:
        app.ingest(MemoryStore(), "A", batch(hall="B"), START + 30)
    assert refused.value.status == 403


@pytest.mark.parametrize("change", [
    {"window": START + 7}, {"window": "soon"}, {"window": True}, {"readings": []},
    {"readings": [[[24, 5, 50]] * 50] * 3}, {"readings": [[[float("nan"), 5, 50, 2]] * 50] * 3},
    {"window": START + 30_000}])
def test_badly_shaped_batches_are_refused(change):
    store = MemoryStore()
    with pytest.raises(app.Refused):
        app.ingest(store, "A", {**batch(), **change}, START + 30)
    assert not store.items and not store.raw


def test_broken_sensor_is_flagged_not_treated_as_heat():
    store, bad = MemoryStore(), batch()
    for sample in bad["readings"]:
        sample[0][0], sample[1][0] = 900.0, None
    app.ingest(store, "A", bad, START + 30)
    assert store.get("A", "STATUS")["levels"][:3] == ["sensor", "sensor", "ok"]
