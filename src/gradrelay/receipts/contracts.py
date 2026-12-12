from dataclasses import dataclass, asdict
import math

@dataclass(frozen=True)
class Sample:
    window: str
    sample: str
    revision: int
    gradient: tuple
    weight: float
    valid: bool = True

    @classmethod
    def parse(cls, value):
        if not isinstance(value, dict):
            raise ValueError("sample must be an object")
        for key in ("window", "sample"):
            if not isinstance(value.get(key), str) or not value[key]:
                raise ValueError(key + " must be a nonempty string")
        revision = value.get("revision", 1)
        if type(revision) is not int or revision < 1:
            raise ValueError("revision must be positive integer")
        valid = value.get("valid", True)
        if type(valid) is not bool:
            raise ValueError("valid must be boolean")
        if not valid:
            return cls(value["window"], value["sample"], revision, (), 0.0, False)
        raw = value.get("gradient")
        if not isinstance(raw, list) or not raw or len(raw) > 256:
            raise ValueError("gradient dimension must be 1..256")
        if any(type(x) not in (int, float) for x in raw):
            raise ValueError("gradient must contain numbers")
        gradient = tuple(float(x) for x in raw)
        weight = value.get("weight", 1.0)
        if type(weight) not in (float, int):
            raise ValueError("weight must be numeric")
        weight = float(weight)
        if not math.isfinite(weight) or weight <= 0:
            raise ValueError("weight must be positive finite")
        if not all(math.isfinite(x) for x in gradient):
            raise ValueError("gradient must be finite")
        return cls(value["window"], value["sample"], revision, gradient, weight)

    def object(self):
        result = asdict(self)
        result["gradient"] = list(self.gradient)
        return result
