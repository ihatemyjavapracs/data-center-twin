"""The version we show people: 10 racks, one alert, one "fail the cooling" button."""
from backend import app
from tests.helpers import World


def test_ten_racks_normal_day_has_no_alerts(small_size):
    world = World(halls="A")
    world.run(24 * 60)
    status = app.building(world.store, world.now)["halls"]["A"]["status"]
    assert status["levels"] == ["ok"] * 10
    assert world.store.newest("A", "E#", 100) == []


def test_fail_the_cooling_then_repair(small_size):
    world = World(halls="A")
    world.run(2)
    app.start_drill(world.store, "A", "cooling", 300, world.now)
    world.run(4)
    levels = app.building(world.store, world.now)["halls"]["A"]["status"]["levels"]
    assert levels[:5].count("warning") >= 3 and levels[5:] == ["ok"] * 5
    app.repair(world.store, "A", world.now)
    world.run(30)
    assert world.store.newest("A", "D#", 1)[0]["recovered"]
    assert app.building(world.store, world.now)["halls"]["A"]["status"]["levels"] == ["ok"] * 10
