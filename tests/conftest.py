import pytest

import config


@pytest.fixture(autouse=True)
def full_size(monkeypatch):
    """The older tests were written for 200 racks, so they keep running at that size."""
    use(monkeypatch, "full")


@pytest.fixture
def small_size(full_size, monkeypatch):
    use(monkeypatch, "small")


def use(monkeypatch, size):
    monkeypatch.setattr(config, "HALLS", config.SIZES[size]["halls"])
    monkeypatch.setattr(config, "RACKS", config.SIZES[size]["racks"])
