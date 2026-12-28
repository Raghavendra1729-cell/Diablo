import time


class Clock:
    """Milliseconds per stage of one request."""

    def __init__(self):
        self.start = time.perf_counter()
        self.ms: dict[str, int] = {}

    def add(self, stage: str, since: float) -> None:
        self.ms[stage] = self.ms.get(stage, 0) + round((time.perf_counter() - since) * 1000)

    def elapsed(self) -> int:
        return round((time.perf_counter() - self.start) * 1000)
