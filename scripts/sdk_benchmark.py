"""Offline collector simulation. No requests are issued."""

import time
import tracemalloc
from threading import Event

from tracely import Monitor


class Offline(Monitor):
    def __init__(self):
        self.release = Event()
        super().__init__("", "", capacity=128)

    def send(self, event):
        self.release.wait(15)


def main():
    monitor = Offline()
    tracemalloc.start()
    try:
        start = time.perf_counter_ns()
        for _ in range(10000):
            with monitor.span("workflow", "support"):
                pass
        duration = (time.perf_counter_ns() - start) / 10000
        _, peak = tracemalloc.get_traced_memory()
        print(
            f"Mean {duration / 1000:.1f} us, traced peak {peak} bytes, dropped {monitor.drops} of 10000"
        )
        assert monitor.queue.qsize() <= 128
    finally:
        tracemalloc.stop()
        monitor.release.set()
        monitor.close()


if __name__ == "__main__":
    main()
