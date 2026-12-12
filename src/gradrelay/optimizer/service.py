import hashlib
import json
from .contracts import Config, State
from .momentum import advance, replay, displacement

def initialize(parameters, config):
    settings = Config.parse(config)
    state = State.parse({"parameters": parameters, "velocity": [0.0]*len(parameters), "step": 0})
    return {"initial": state.object(), "current": state.object(), "config": settings.object()}

def step(value, gradient):
    settings = Config.parse(value["config"])
    state = State.parse(value["current"])
    result, diagnostic = advance(state, gradient, settings)
    return {**value, "current": result.object()}, diagnostic

def recompute(value, aggregates):
    state, transitions = replay(State.parse(value["initial"]), aggregates, Config.parse(value["config"]))
    return {**value, "current": state.object()}, transitions

def fingerprint(value):
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode()).hexdigest()

def validate(value):
    initial = State.parse(value["initial"])
    current = State.parse(value["current"])
    Config.parse(value["config"])
    if len(initial.parameters) != len(current.parameters):
        raise ValueError("checkpoint parameter dimension mismatch")
    if initial.step != 0:
        raise ValueError("initial checkpoint must precede training")
    return fingerprint(value)

def movement(value):
    return displacement(State.parse(value["initial"]), State.parse(value["current"]))

def verify_trajectory(optimizer, receipts):
    from .verification import TrajectoryVerifier
    return TrajectoryVerifier(optimizer).verify(receipts)

def project(optimizer, gradients):
    from .verification import TrajectoryVerifier
    return TrajectoryVerifier(optimizer).projection(gradients)
