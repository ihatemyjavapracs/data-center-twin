"""One command for the whole thing: backend, simulator and live page.

    python -m tools.demo

Add --aws to use the backend on AWS instead of the one on this computer.

It opens the page in your browser and stops by itself after 30 minutes.
"""
import json
import sys
import threading
import time
import webbrowser

from backend import local_server
from simulator import run
from tools.aws import ADDRESSES


def main():
    ingest = None
    if "--aws" in sys.argv:
        if not ADDRESSES.exists():
            sys.exit("The backend is not on AWS yet. Run:  python -m tools.aws up")
        addresses = json.loads(ADDRESSES.read_text())
        ingest, local_server.AWS_API = addresses["ingest_url"], addresses["api_url"]
    try:
        server = local_server.start()
    except OSError:
        sys.exit("Port 8000 is busy. Close the other window that is running the demo, then try again.")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = local_server.page_address()
    print("Backend: " + ("AWS, Mumbai" if ingest else "this computer"))
    print(f"Live page: {address}\nPress Ctrl+C to stop early.\n")
    webbrowser.open(address)
    run.main(ingest)
    time.sleep(15)          # gives the page time to show that the simulator stopped


if __name__ == "__main__":
    main()
