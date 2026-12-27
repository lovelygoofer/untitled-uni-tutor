"""Conservative estimates based on observed transfer work, not fixed durations."""

from dataclasses import dataclass


@dataclass
class DownloadEstimate:
    sizes: list[int | None]
    started: float
    done: int = 0
    received: int = 0
    current: int = 0
    successful: int = 0
    successful_seconds: float = 0
    processing_seconds: float = 0

    def remaining(self, now: float) -> int | None:
        """Estimate download time; unknown-size files need a completed sample."""
        elapsed = now - self.started - self.processing_seconds
        if elapsed < 1 or not self.received or self.done >= len(self.sizes):
            return None
        remaining = self.sizes[self.done :]
        known = sum(size or 0 for size in remaining)
        unknown = sum(size is None for size in remaining)
        if remaining[0] is not None:
            known -= min(self.current, remaining[0])
        if unknown and not self.successful:
            return None
        rate = self.received / elapsed
        seconds = known / rate
        if unknown:
            seconds += unknown * self.successful_seconds / self.successful
        return max(1, round(seconds))
