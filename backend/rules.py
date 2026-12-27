"""The maths: turning readings into summaries, and summaries into warnings.

Nothing here talks to AWS, so every rule can be tested on a laptop.
"""

import config

SAMPLE_SECONDS = 10      # each rack is measured this often
WINDOW_SECONDS = 30      # readings are sent in batches this long

LIMIT_C = 32.0           # ASHRAE class A1 allowable maximum
WARN_MINUTES = 10        # warn if the limit is closer than this
TREND_POINTS = 6         # 6 summaries x 30 seconds = 3 minutes
MIN_RISE = 0.2           # ignore rises slower than this (C per minute)
FEED_RATING_KW = 6.0     # what one power feed can safely carry for one rack

# A sensor value outside these ranges is a broken sensor, not a hot rack.
BELIEVABLE = {"temp": (0, 80), "power": (0, 30), "humidity": (0, 100), "feed_a": (0, 30)}


def slope(values):
    """Rise per step of the best straight line through the values (least squares)."""
    n = len(values)
    mean_x = (n - 1) / 2
    mean_y = sum(values) / n
    top = sum((x - mean_x) * (y - mean_y) for x, y in enumerate(values))
    bottom = sum((x - mean_x) ** 2 for x in range(n))
    return top / bottom


def minutes_to_limit(temps):
    """Minutes until the trend reaches the limit, or None if it is not rising."""
    rise_per_minute = slope(temps) * 60 / WINDOW_SECONDS
    if rise_per_minute < MIN_RISE:
        return None
    return max(0.0, (LIMIT_C - temps[-1]) / rise_per_minute)


def rack_level(temps):
    """'ok', 'warning', 'critical' or 'sensor' from a rack's recent temperatures.

    The warning needs two predictions in a row, so one noisy reading is not enough.
    """
    if not temps or temps[-1] is None:
        return "sensor"
    temps = [t for t in temps if t is not None]
    if temps[-1] >= LIMIT_C:
        return "critical"
    if len(temps) < 4:
        return "ok"
    now = minutes_to_limit(temps[-TREND_POINTS:])
    before = minutes_to_limit(temps[:-1][-TREND_POINTS:])
    if now is not None and before is not None and max(now, before) < WARN_MINUTES:
        return "warning"
    return "ok"


def summarise(readings):
    """Average three samples per rack into one row: temp, power, humidity, feed A.

    readings: list of samples; each sample holds [temp, power, humidity, feed_a] per rack.
    """
    rows = []
    for rack in range(config.RACKS):
        row = []
        for position, name in enumerate(("temp", "power", "humidity", "feed_a")):
            low, high = BELIEVABLE[name]
            good = [s[rack][position] for s in readings
                    if s[rack][position] is not None and low <= s[rack][position] <= high]
            row.append(round(sum(good) / len(good), 2) if good else None)
        rows.append(row)
    return rows


def feed_a_lost(rows):
    """True when racks are drawing power but none of it comes from feed A."""
    power = sum(r[1] or 0 for r in rows)
    feed_a = sum(r[3] or 0 for r in rows)
    return power > 1 and feed_a < 0.02 * power


def check_hall(recent):
    """Health of one hall. recent: summaries (lists of rows), oldest first."""
    latest = recent[-1]
    levels = [rack_level([rows[rack][0] for rows in recent]) for rack in range(config.RACKS)]
    lost = feed_a_lost(latest)
    soonest = [minutes_to_limit([rows[i][0] for rows in recent if rows[i][0] is not None][-TREND_POINTS:])
               for i, level in enumerate(levels) if level == "warning"]
    return {
        "levels": levels,
        "minutes_left": round(min(soonest), 1) if soonest else None,
        "feed_a_lost": lost,
        "feed_b_overloaded": [i for i, r in enumerate(latest) if lost and (r[1] or 0) > FEED_RATING_KW],
    }
