from .contracts import Window

class Plan:
    def __init__(self, definitions=()):
        self._windows = {}
        self._sequence = {}
        for value in definitions:
            self.add(Window.parse(value))

    def add(self, window):
        old = self._windows.get(window.name)
        if old is not None:
            if old != window:
                raise ValueError("window definition immutable")
            return False
        if window.sequence in self._sequence:
            raise ValueError("sequence already assigned")
        self._windows[window.name] = window
        self._sequence[window.sequence] = window.name
        return True

    def get(self, name):
        if name not in self._windows:
            raise ValueError("unknown window")
        return self._windows[name]

    def ordered(self):
        return [self._windows[self._sequence[key]] for key in sorted(self._sequence)]

    def export(self):
        return [window.object() for window in self.ordered()]

    def readiness(self, name, rows):
        definition = self.get(name)
        supplied = {row["sample"] for row in rows if row["valid"]}
        expected = set(definition.members)
        extras = supplied - expected
        if extras:
            raise ValueError("unplanned logical samples: " + ",".join(sorted(extras)))
        for row in rows:
            if row["valid"] and len(row["gradient"]) != definition.dimension:
                raise ValueError("gradient dimension differs from plan")
        missing = sorted(expected - supplied)
        return {"ready": not missing, "missing": missing,
                "present": sorted(supplied), "sequence": definition.sequence}

    def suffix(self, name):
        first = self.get(name).sequence
        return [window.name for window in self.ordered() if window.sequence >= first]

    def predecessor(self, name):
        sequence = self.get(name).sequence
        earlier = [w for w in self.ordered() if w.sequence < sequence]
        return earlier[-1].name if earlier else None
