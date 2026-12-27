"""One command for the whole thing: backend, simulator and live page.

    python -m tools.demo

It opens the page in your browser and stops by itself after 30 minutes.
"""
import sys
import threading
import time
import webbrowser

from backend import local_server
from simulator import run


def main():
    try:
        server = local_server.start()
    except OSError:
        sys.exit("Port 8000 is busy. Close the other window that is running the demo, then try again.")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = local_server.page_address()
    print(f"Live page: {address}\nPress Ctrl+C to stop early.\n")
    webbrowser.open(address)
    run.main()
    time.sleep(15)          # gives the page time to show that the simulator stopped


if __name__ == "__main__":
    main()
