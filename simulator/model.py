"""A pretend data hall with 2 cooling units.

Simple physics: each rack drifts towards a "settling" temperature. More power means
hotter; less cooling means hotter; and hot neighbours share some heat.
"""
import math
import random

import config

COLD_AIR_C = 20.0
HEAT_PER_KW = 0.8        # settling rise above cold air, per kW, at full cooling
COOLING_LEFT = 0.25      # share of cooling that still reaches racks after a unit fails
SETTLE_SECONDS = 480     # how slowly a rack's temperature moves
SHARED_HEAT = 0.15       # how strongly the hall average pulls each rack


class Hall:
    def __init__(self, name, seed=0, hour=0.0):
        self.name = name
        self.random = random.Random(f"{name}-{seed}")
        self.base_kw = [self.random.uniform(3.5, 6.5) for _ in range(config.RACKS)]
        self.cooling_failed = False     # unit 1 cools the first half of the racks
        self.feed_a_failed = False
        self.temps = [self.settling(i, hour) for i in range(config.RACKS)]

    def power(self, rack, hour):
        """Busiest at 3 pm, quietest at 3 am."""
        return self.base_kw[rack] * (0.8 + 0.2 * math.cos((hour - 15) / 24 * 2 * math.pi))

    def settling(self, rack, hour):
        cooling = COOLING_LEFT if self.cooling_failed and rack < config.RACKS // 2 else 1.0
        return COLD_AIR_C + HEAT_PER_KW * self.power(rack, hour) / cooling

    def step(self, seconds, hour):
        """Move time forward and return one sample: for each rack [temp, power, humidity, feed A]."""
        average = sum(self.temps) / config.RACKS
        sample = []
        for i in range(config.RACKS):
            target = self.settling(i, hour) + SHARED_HEAT * (average - self.temps[i])
            self.temps[i] += (target - self.temps[i]) * seconds / SETTLE_SECONDS
            power = max(0, self.power(i, hour) + self.random.gauss(0, 0.05))
            humidity = 50 - 1.5 * (self.temps[i] - 24) + self.random.gauss(0, 0.5)   # warm air reads drier
            sample.append([round(self.temps[i] + self.random.gauss(0, 0.1), 2), round(power, 2),
                           round(min(100, max(0, humidity)), 1),
                           0.0 if self.feed_a_failed else round(power / 2, 2)])
        return sample
