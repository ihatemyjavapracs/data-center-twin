"""How big the pretend data center is. Change SIZE to grow it."""
import os

SIZES = {
    "small": {"halls": ("A",), "racks": 10},                   # what we use now
    "full": {"halls": ("A", "B", "C", "D"), "racks": 50},      # later: 200 racks
}

SIZE = os.environ.get("TWIN_SIZE", "small")
HALLS = SIZES[SIZE]["halls"]
RACKS = SIZES[SIZE]["racks"]          # racks in each hall
