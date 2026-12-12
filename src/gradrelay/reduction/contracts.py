from dataclasses import dataclass, asdict
import math

@dataclass(frozen=True)
class Aggregate:
    window: str
    gradient: tuple
    mass: float
    count: int
    evidence: str

    @classmethod
    def parse(cls, value):
        if not isinstance(value, dict):
            raise ValueError("aggregate must be an object")
        gradient = value.get("gradient")
        mass = value.get("mass")
        count = value.get("count")
        if not isinstance(gradient, list) or not gradient:
            raise ValueError("aggregate gradient required")
        if any(type(x) not in (float, int) or not math.isfinite(x) for x in gradient):
            raise ValueError("aggregate gradient must be finite")
        if type(mass) not in (float, int) or not math.isfinite(mass) or mass <= 0:
            raise ValueError("aggregate mass must be positive")
        if type(count) is not int or count < 1:
            raise ValueError("aggregate count required")
        window = value.get("window")
        evidence = value.get("evidence")
        if not isinstance(window, str) or not window:
            raise ValueError("aggregate window required")
        if not isinstance(evidence, str) or len(evidence) != 64:
            raise ValueError("aggregate evidence required")
        return cls(window, tuple(gradient), float(mass), count, evidence)

    def object(self):
        value = asdict(self)
        value["gradient"] = list(self.gradient)
        return value
