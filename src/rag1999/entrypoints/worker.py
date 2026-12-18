"""M0 readiness only. No task processing or model calls."""

import signal
from threading import Event

from rag1999.bootstrap import archive


def main() -> None:
    stop = Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    archive().count()
    print("Worker ready (offline, idle)", flush=True)
    stop.wait()


if __name__ == "__main__":
    main()
