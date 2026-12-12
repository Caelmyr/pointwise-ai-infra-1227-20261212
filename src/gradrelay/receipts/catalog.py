import hashlib
import json
from .contracts import Sample

class Catalog:
    def __init__(self, records=()):
        self._records = {}
        for record in records:
            self.insert(Sample.parse(record))

    def insert(self, row):
        key = (row.window, row.sample, row.revision)
        previous = self._records.get(key)
        if previous is not None and previous != row:
            raise ValueError("conflicting content for immutable revision")
        self._records[key] = row
        return previous is None

    def latest(self, window):
        chosen = {}
        for row in self._records.values():
            if row.window != window:
                continue
            previous = chosen.get(row.sample)
            if previous is None or row.revision > previous.revision:
                chosen[row.sample] = row
        return [chosen[key] for key in sorted(chosen)]

    def export(self):
        return [self._records[key].object() for key in sorted(self._records)]

    def fingerprint(self, window):
        payload = [row.object() for row in self.latest(window)]
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
        return hashlib.sha256(raw.encode()).hexdigest()

    def history(self, window, sample):
        return [self._records[key].object() for key in sorted(self._records)
                if key[:2] == (window, sample)]

    def windows(self):
        return sorted({row.window for row in self._records.values()})

    def dimensions(self, window):
        return sorted({len(row.gradient) for row in self.latest(window) if row.valid})

    def counts(self):
        return {window: len(self.latest(window)) for window in self.windows()}
