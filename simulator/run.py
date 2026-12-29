"""Runs the simulated data center: 10 racks for now. Stops by itself.

    python -m simulator.run --minutes 30
"""
import argparse
import time
from datetime import datetime

import config
from simulator.gateway import Gateway, http_sender
from simulator.model import Hall
from tools.make_secrets import LOCAL, load_secrets

SAMPLE, WINDOW = 10, 30
LONGEST_RUN = 240       # minutes


def hour_of_day(now):
    local = datetime.fromtimestamp(now)
    return local.hour + local.minute / 60


def apply(hall, command):
    failed = command["action"] == "fail"
    if command["kind"] == "cooling":
        hall.cooling_failed = failed
    if command["kind"] == "power":
        hall.feed_a_failed = failed
    if command["kind"] != "network":
        print(f"  Hall {hall.name}: {command['kind']} {'FAILED' if failed else 'repaired'} (drill)")
    else:
        print(f"  Hall {hall.name}: network cut for {command['seconds']} seconds (drill)")


def run(halls, gateways, windows, clock=time.time, sleep=time.sleep, show=print, ends=True):
    """Produce and send this many 30-second windows, then stop."""
    window = -(-int(clock()) // WINDOW) * WINDOW       # round up to the next half minute
    for number in range(windows):
        samples = {h.name: [] for h in halls}
        for step in range(WINDOW // SAMPLE):
            due = window + (step + 1) * SAMPLE
            sleep(max(0, due - clock()))
            for hall in halls:
                samples[hall.name].append(hall.step(SAMPLE, hour_of_day(due)))
        for hall, gateway in zip(halls, gateways):
            gateway.save(window, samples[hall.name], last=ends and number == windows - 1)
            for command in gateway.send_waiting(clock()):
                apply(hall, command)
        show(f"{number + 1}/{windows}  hottest rack {max(max(h.temps) for h in halls):.1f} C  "
             f"stored {sum(g.count('stored') for g in gateways)}  waiting {sum(g.count('waiting') for g in gateways)}")
        window += WINDOW


def main(address=None):
    parser = argparse.ArgumentParser(description="Simulated data center")
    parser.add_argument("--minutes", type=int, default=30, help="how long to run (default 30, most 240)")
    parser.add_argument("--url", default=address or "http://127.0.0.1:8000/ingest")
    parser.add_argument("--aws", action="store_true", help="used by tools.demo: send to the backend on AWS")
    options = parser.parse_args()
    if not 1 <= options.minutes <= LONGEST_RUN:
        parser.error(f"--minutes must be between 1 and {LONGEST_RUN}")
    secrets = load_secrets()["halls"]
    halls = [Hall(name, hour=hour_of_day(time.time())) for name in config.HALLS]
    gateways = [Gateway(h.name, http_sender(options.url, h.name, secrets[h.name]), LOCAL / "outbox.db") for h in halls]
    print(f"Simulating {len(halls) * config.RACKS} racks for {options.minutes} minutes. All data is simulated.")
    try:
        run(halls, gateways, options.minutes * 2)
    except KeyboardInterrupt:
        pass
    print("Simulator stopped. Unsent batches stay on disk and go out next time.")


if __name__ == "__main__":
    main()
