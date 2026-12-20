import re
from collections import deque


RAID_PATTERN = re.compile(r"\b(?:boss\s*raid|elite\s*raid|transferred)\b", re.IGNORECASE)
TIME_PATTERN = re.compile(r"^\s*([01]?\d|2[0-3]):([0-5]\d)\b")


class AlertTracker:
    """Choose one newest alert per image and remember previously visible text."""

    def __init__(self):
        self.initialized = False
        self.seen = set()
        self.history = deque()
        self.latest_minute = None

    def update(self, lines):
        messages = []
        for text in lines:
            # OCR returns visual lines; keep wrapped continuations with their
            # timestamped message so the alert includes the full message.
            if messages and not TIME_PATTERN.match(text) and TIME_PATTERN.match(messages[-1]):
                messages[-1] += ' ' + text
            else:
                messages.append(text)
        candidates = []
        newest = self.latest_minute
        for index, text in enumerate(messages):
            key = ' '.join(text.casefold().split())
            match = TIME_PATTERN.match(text)
            minute = None
            if match:
                minute = int(match[1]) * 60 + int(match[2])
                if self.latest_minute is not None:
                    # Interpret midnight as forward progress, not an older log.
                    minute = self.latest_minute + (minute - self.latest_minute % 1440 + 720) % 1440 - 720
                newest = minute if newest is None else max(newest, minute)
            if (self.initialized and key not in self.seen and RAID_PATTERN.search(text)
                    and (minute is None or self.latest_minute is None or minute >= self.latest_minute)):
                candidates.append((minute if minute is not None else (newest or 0), index, text))
            if key not in self.seen:
                self.seen.add(key)
                self.history.append(key)
        self.latest_minute = newest
        self.initialized = True
        while len(self.history) > 4096:
            self.seen.discard(self.history.popleft())
        return max(candidates)[2] if candidates else None
