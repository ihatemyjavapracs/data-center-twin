"""Sends many batches quickly, some of them twice, then counts what was stored.

    python -m tools.load_test --batches 2000

It runs its own backend on this laptop, so the numbers describe the laptop, not AWS.
"""
import argparse
import gzip
import json
import threading
import time

import config
from backend import local_server
from backend.storage import MemoryStore
from simulator.gateway import http_sender
from simulator.model import Hall
from tools.make_secrets import load_secrets


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--batches", type=int, default=2000, help="different batches, shared by the halls")
    options = parser.parse_args()
    store = MemoryStore()
    server = local_server.start(port=0, store=store)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/ingest"
    secrets, each = load_secrets()["halls"], options.batches // len(config.HALLS)
    first = int(time.time()) // 30 * 30 - each * 30
    times, failures = [], []

    def one_hall(name):
        hall, send = Hall(name), http_sender(url, name, secrets[name])
        for number in range(each):
            body = json.dumps({"hall": name, "window": first + number * 30,
                               "readings": [hall.step(10, 12) for _ in range(3)]})
            for _ in range(2 if number % 10 == 0 else 1):       # every tenth batch is sent twice
                begin = time.perf_counter()
                status, _answer = send(body)
                times.append(time.perf_counter() - begin)
                if status != 200:
                    failures.append(status)

    begin = time.perf_counter()
    threads = [threading.Thread(target=one_hall, args=(name,)) for name in config.HALLS]
    [t.start() for t in threads]
    [t.join() for t in threads]
    seconds = time.perf_counter() - begin
    server.shutdown()

    stored = 0
    for raw in store.raw.values():
        stored += sum(len(sample) for sample in json.loads(gzip.decompress(raw))["readings"])
    summaries = sum(len(store.newest(h, "T#", 10 ** 6)) for h in config.HALLS)
    times.sort()
    print(f"Requests sent:             {len(times)} ({len(times) - each * len(config.HALLS)} of them deliberate repeats)")
    print(f"Failed requests:           {len(failures)}")
    print(f"Different readings sent:   {each * len(config.HALLS) * 3 * config.RACKS}")
    print(f"Readings stored:           {stored}")
    print(f"Batches sent / summaries:  {each * len(config.HALLS)} / {summaries}")
    print(f"Time:                      {seconds:.1f} s ({len(times) / seconds:.0f} requests a second)")
    print(f"Slowest 5% took at least:  {times[int(len(times) * 0.95)] * 1000:.1f} ms")
    print("Ran on this computer only. Nothing was sent to AWS.")


if __name__ == "__main__":
    main()
