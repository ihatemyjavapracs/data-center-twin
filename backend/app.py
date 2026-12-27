"""The two jobs the backend does: accept batches, and answer the web page.

Both run unchanged on a laptop (local_server.py) and in AWS Lambda (handlers.py).
"""
import hashlib
import hmac
import math

import config
from backend import rules

OFFLINE_AFTER = 75            # no batch for 75 seconds means the hall is offline
FRESH_SECONDS = 90            # older batches are stored but never raise an alarm
KEEP_SUMMARIES = 7 * 24 * 3600
DRILLS = ("cooling", "power", "network")


class Refused(Exception):
    """The request is wrong. Sending it again will not help."""

    def __init__(self, status, reason):
        super().__init__(reason)
        self.status = status


def secret_matches(secret, expected_hash):
    """Compare a secret with its stored hash. AWS never holds the secret itself."""
    actual = hashlib.sha256((secret or "").encode()).hexdigest()
    return bool(expected_hash) and hmac.compare_digest(actual, expected_hash)


def window_key(window):
    return f"T#{window:012d}"      # fixed width, so text order is time order


def check_batch(hall, batch):
    """Refuse a batch that is not shaped like 3 samples of every rack."""
    if not isinstance(batch, dict) or batch.get("hall") != hall:
        raise Refused(403, "a hall may only send its own readings")
    window = batch.get("window")
    if type(window) is not int or not 0 < window < 10 ** 12 or window % rules.WINDOW_SECONDS:
        raise Refused(400, "bad window")
    samples = batch.get("readings")
    if not isinstance(samples, list) or len(samples) != rules.WINDOW_SECONDS // rules.SAMPLE_SECONDS:
        raise Refused(400, "wrong number of samples")
    for sample in samples:
        if not isinstance(sample, list) or len(sample) != config.RACKS:
            raise Refused(400, "wrong number of racks")
        for rack in sample:
            if not isinstance(rack, list) or len(rack) != 4 or not all(
                    v is None or (type(v) in (int, float) and math.isfinite(v)) for v in rack):
                raise Refused(400, "bad reading")


# ---------------------------------------------------------------- accept a batch

def ingest(store, hall, batch, now):
    """Store one batch. Safe to repeat: the same batch always lands in the same place."""
    check_batch(hall, batch)
    window = batch["window"]
    if window > now + 60:
        raise Refused(400, "batch is from the future")

    store.put_raw(f"raw/{hall}/{window}.json.gz", batch)
    rows = rules.summarise(batch["readings"])
    duplicate = store.put(hall, window_key(window), {"window": window, "rows": rows}, KEEP_SUMMARIES)

    status = store.get(hall, "STATUS") or {"window": 0, "levels": ["ok"] * config.RACKS}
    note_outage(store, hall, status, now)
    fresh = now - (window + rules.WINDOW_SECONDS) <= FRESH_SECONDS
    if fresh and window > status["window"]:
        recent = [s["rows"] for s in store.newest(hall, "T#", rules.TREND_POINTS + 1, f"{window:012d}")
                  if window - s["window"] <= (rules.TREND_POINTS + 1) * rules.WINDOW_SECONDS]
        health = rules.check_hall(recent)
        note_changes(store, hall, status, health, now)
        status.update(health, window=window)
    status["last_seen"] = now
    status["waiting"] = batch.get("waiting", 0)
    status["stopped"] = bool(batch.get("last"))
    commands = run_drill(store, hall, status, window, now, fresh)
    store.put(hall, "STATUS", status)
    return {"stored": True, "duplicate": duplicate, "commands": commands}


def add_event(store, hall, now, text, racks=()):
    # The text is part of the key, so repeating the same event cannot add a second copy.
    store.put(hall, f"E#{int(now):012d}#{text}", {"time": now, "hall": hall, "text": text, "racks": list(racks)},
              KEEP_SUMMARIES)


def note_changes(store, hall, old, new, now):
    """Write to the timeline only when something changes, not every 30 seconds."""
    for level in ("warning", "critical", "sensor"):
        racks = [i + 1 for i, (a, b) in enumerate(zip(old["levels"], new["levels"])) if b == level and a != b]
        if racks:
            add_event(store, hall, now, level, racks)
    if any(l != "ok" for l in old["levels"]) and all(l == "ok" for l in new["levels"]):
        add_event(store, hall, now, "all racks ok")
    if new["feed_a_lost"] != old.get("feed_a_lost", False):
        add_event(store, hall, now, "feed A lost" if new["feed_a_lost"] else "feed A back")


def note_outage(store, hall, status, now):
    """The hall is talking again. If it was silent too long, record the gap."""
    last_seen = status.get("last_seen")
    if last_seen and not status.get("stopped") and now - last_seen > OFFLINE_AFTER:
        status["offline_since"] = last_seen + OFFLINE_AFTER
        add_event(store, hall, status["offline_since"], "hall offline")
        add_event(store, hall, now, "hall back online")


# ---------------------------------------------------------------- failure drills
# A drill moves through: asked -> started -> detected -> repairing -> recovered.
# Every time is taken from the server clock, so the laptop clock does not matter.

def finished(drill):
    return not drill or bool(drill.get("recovered") or drill.get("cancelled"))


def run_drill(store, hall, status, window, now, fresh):
    """Hand waiting drill commands to the simulator and time what happens."""
    drill = store.get(hall, "DRILL")
    if finished(drill):
        return []
    kind, commands = drill["kind"], []

    if status["stopped"]:
        drill["cancelled"] = now            # the simulator has ended, so the drill has too
    elif not drill.get("started") or drill["start_window"] == window:
        # Same window again means our last answer got lost, so give the command again.
        drill.update(started=now, start_window=window)
        commands.append({"kind": kind, "action": "fail", "seconds": drill["seconds"]})
    elif kind == "network":
        # The network repairs itself after the set time; catching up is the recovery.
        if status.get("offline_since", 0) > drill["started"]:
            drill["detected"] = drill.get("detected") or status["offline_since"]
        if now - drill["started"] >= drill["seconds"]:
            drill["repaired"] = drill.get("repaired") or now
            if status["waiting"] == 0:
                drill["recovered"] = now
    elif fresh:
        failing = (status.get("feed_a_lost") if kind == "power"
                   else any(l in ("warning", "critical") for l in status["levels"]))
        if failing and not drill.get("detected"):
            drill["detected"] = now
        if drill.get("repair_asked") and drill.get("repair_window", window) == window:
            drill.update(repaired=now, repair_window=window)
            commands.append({"kind": kind, "action": "repair"})
        elif drill.get("repaired") and not failing:
            drill["recovered"] = now
    store.put(hall, "DRILL", drill)
    if finished(drill) and drill.get("started"):
        store.put(hall, f"D#{int(drill['started']):012d}", drill)
    return commands


def start_drill(store, hall, kind, seconds, now):
    if hall not in config.HALLS or kind not in DRILLS:
        raise Refused(400, "unknown hall or drill")
    if type(seconds) is not int or not 90 <= seconds <= 1800:
        raise Refused(400, "seconds must be between 90 and 1800")
    current = store.get(hall, "DRILL")
    if not finished(current) and now - current["asked"] < 7200:
        raise Refused(409, "this hall already has a drill running")
    drill = {"hall": hall, "kind": kind, "seconds": seconds, "asked": now}
    store.put(hall, "DRILL", drill)
    return drill


def repair(store, hall, now):
    drill = store.get(hall, "DRILL") if hall in config.HALLS else None
    if finished(drill):
        raise Refused(409, "no drill is running in this hall")
    drill["repair_asked"] = now
    store.put(hall, "DRILL", drill)
    return drill


# ---------------------------------------------------------------- answer the web page

def building(store, now):
    """The latest picture of every hall."""
    halls = {}
    for hall in config.HALLS:
        status = store.get(hall, "STATUS")
        latest = store.newest(hall, "T#", 1)
        state = "no data"
        if status:
            silent = now - status["last_seen"] > OFFLINE_AFTER
            state = "stopped" if status["stopped"] else "offline" if silent else "live"
        halls[hall] = {"state": state, "status": status, "drill": store.get(hall, "DRILL"),
                       "latest": latest[0] if latest else None}
    return {"simulated": True, "now": now, "halls": halls}


def rack_history(store, hall, rack, minutes):
    if hall not in config.HALLS or not 1 <= rack <= config.RACKS or not 1 <= minutes <= 720:
        raise Refused(400, "unknown rack or too long a time")
    summaries = store.newest(hall, "T#", minutes * 60 // rules.WINDOW_SECONDS)
    return {"simulated": True, "hall": hall, "rack": rack,
            "points": [[s["window"], *s["rows"][rack - 1]] for s in summaries]}


def timeline(store):
    events = [e for hall in config.HALLS for e in store.newest(hall, "E#", 50)]
    drills = [d for hall in config.HALLS for d in store.newest(hall, "D#", 20)]
    return {"simulated": True, "events": sorted(events, key=lambda e: -e["time"]),
            "drills": sorted(drills, key=lambda d: -d["started"])}
