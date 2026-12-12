from dataclasses import dataclass, asdict
import math

@dataclass(frozen=True)
class Config:
    learning_rate: float
    momentum: float
    clip_norm: float

    @classmethod
    def parse(cls, value):
        if not isinstance(value, dict):
            raise ValueError("optimizer config required")
        values = [value.get(key) for key in ("learning_rate", "momentum", "clip_norm")]
        if any(type(x) not in (float, int) or not math.isfinite(x) for x in values):
            raise ValueError("optimizer config must be finite numeric")
        rate, momentum, clip = map(float, values)
        if rate <= 0 or not 0 <= momentum < 1 or clip <= 0:
            raise ValueError("invalid optimizer range")
        return cls(rate, momentum, clip)

    def object(self):
        return asdict(self)

@dataclass(frozen=True)
class State:
    parameters: tuple
    velocity: tuple
    step: int

    @classmethod
    def parse(cls, value):
        parameters = value.get("parameters")
        velocity = value.get("velocity")
        step = value.get("step")
        if not isinstance(parameters, list) or not parameters or len(parameters) > 256:
            raise ValueError("invalid parameter dimension")
        if not isinstance(velocity, list) or len(velocity) != len(parameters):
            raise ValueError("velocity dimension mismatch")
        if any(type(x) not in (int, float) or not math.isfinite(x)
               for x in parameters + velocity):
            raise ValueError("optimizer state must be finite")
        if type(step) is not int or step < 0:
            raise ValueError("invalid step")
        return cls(tuple(parameters), tuple(velocity), step)

    def object(self):
        return {"parameters": list(self.parameters), "velocity": list(self.velocity),
                "step": self.step}
