import math
from .contracts import Config, State

def advance(state, gradient, config):
    if len(gradient) != len(state.parameters):
        raise ValueError("gradient and parameters dimension mismatch")
    if not all(math.isfinite(x) for x in gradient):
        raise ValueError("nonfinite gradient")
    norm = math.hypot(*gradient)
    factor = min(1.0, config.clip_norm/norm) if norm else 1.0
    clipped = tuple(x*factor for x in gradient)
    velocity = tuple(config.momentum*v + g for v, g in zip(state.velocity, clipped))
    parameters = tuple(p-config.learning_rate*v for p, v in zip(state.parameters, velocity))
    if not all(math.isfinite(x) for x in parameters + velocity):
        raise ValueError("optimizer overflow")
    result = State(parameters, velocity, state.step+1)
    return result, {"norm": norm, "scale": factor, "clipped": list(clipped)}

def replay(initial, aggregates, config):
    state = initial
    transitions = []
    for aggregate in aggregates:
        before = state.object()
        state, diagnostics = advance(state, aggregate["gradient"], config)
        transitions.append({"window": aggregate["window"], "before": before,
                            "after": state.object(), "diagnostics": diagnostics})
    return state, transitions

def displacement(before, after):
    if len(before.parameters) != len(after.parameters):
        raise ValueError("state dimension mismatch")
    return [b-a for a, b in zip(before.parameters, after.parameters)]
