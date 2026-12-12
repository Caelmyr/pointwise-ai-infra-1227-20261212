import math
from .contracts import Config, State
from .momentum import advance

class TrajectoryVerifier:
    def __init__(self, optimizer):
        self.initial = State.parse(optimizer["initial"])
        self.current = State.parse(optimizer["current"])
        self.config = Config.parse(optimizer["config"])

    def verify(self, receipts):
        expected = self.initial
        errors = []
        for index, receipt in enumerate(receipts):
            before = State.parse(receipt["before"])
            after = State.parse(receipt["after"])
            if before != expected:
                errors.append({"index": index, "reason": "before_state"})
            calculated, diagnostics = advance(expected, receipt["aggregate"]["gradient"], self.config)
            if after != calculated:
                errors.append({"index": index, "reason": "optimizer_transition"})
            if diagnostics != receipt["diagnostics"]:
                errors.append({"index": index, "reason": "clip_diagnostics"})
            expected = calculated
        if expected != self.current:
            errors.append({"index": len(receipts), "reason": "head_state"})
        return {"valid": not errors, "errors": errors, "steps": len(receipts),
                "recomputed": expected.object()}

    def projection(self, gradients):
        state = self.current
        results = []
        for gradient in gradients:
            state, diagnostic = advance(state, gradient, self.config)
            results.append({"state": state.object(), "diagnostics": diagnostic})
        return results

    def compare(self, other):
        candidate = State.parse(other)
        if len(candidate.parameters) != len(self.current.parameters):
            raise ValueError("comparison dimension mismatch")
        parameter_error = math.hypot(*(a-b for a, b in zip(candidate.parameters, self.current.parameters)))
        velocity_error = math.hypot(*(a-b for a, b in zip(candidate.velocity, self.current.velocity)))
        return {"parameter_distance": parameter_error, "velocity_distance": velocity_error,
                "step_difference": candidate.step-self.current.step}

    def sensitivity(self, gradient, replacement):
        original, _ = advance(self.current, gradient, self.config)
        changed, _ = advance(self.current, replacement, self.config)
        return {"original": original.object(), "replacement": changed.object(),
                "parameter_delta": [b-a for a, b in zip(original.parameters, changed.parameters)],
                "velocity_delta": [b-a for a, b in zip(original.velocity, changed.velocity)]}

    def explain_clipping(self, gradient):
        _, diagnostic = advance(self.current, gradient, self.config)
        return {"global_norm": diagnostic["norm"], "configured_limit": self.config.clip_norm,
                "applied_scale": diagnostic["scale"], "clipped_gradient": diagnostic["clipped"]}
