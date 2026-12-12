import math
from fractions import Fraction
from .weighted import exact_mean
from gradrelay.receipts.service import selected

class GradientDiagnostics:
    def __init__(self, records, window):
        self.rows = [row for row in selected(records, window) if row["valid"]]
        if not self.rows:
            raise ValueError("no gradient evidence for diagnostics")
        self.dimension = len(self.rows[0]["gradient"])
        if any(len(row["gradient"]) != self.dimension for row in self.rows):
            raise ValueError("inconsistent diagnostic dimension")

    def report(self):
        mean, mass = exact_mean(self.rows, self.dimension)
        squares = sum((Fraction.from_float(row["weight"])**2 for row in self.rows), Fraction())
        total = sum((Fraction.from_float(row["weight"]) for row in self.rows), Fraction())
        effective = float(total*total/squares)
        ranges = []
        cancellation = []
        for index in range(self.dimension):
            values = [row["gradient"][index] for row in self.rows]
            ranges.append({"minimum": min(values), "maximum": max(values)})
            signed = sum((Fraction.from_float(row["weight"])*Fraction.from_float(row["gradient"][index])
                          for row in self.rows), Fraction())
            absolute = sum((Fraction.from_float(row["weight"])*abs(Fraction.from_float(row["gradient"][index]))
                            for row in self.rows), Fraction())
            cancellation.append(float(abs(signed)/absolute) if absolute else 1.0)
        return {"mean": mean, "mass": mass, "effective_samples": effective,
                "norm": math.hypot(*mean), "ranges": ranges,
                "retained_fraction": cancellation,
                "minimum_weight": min(row["weight"] for row in self.rows),
                "maximum_weight": max(row["weight"] for row in self.rows)}

    def leave_one_out(self, sample):
        rows = [row for row in self.rows if row["sample"] != sample]
        if len(rows) == len(self.rows):
            raise ValueError("unknown diagnostic sample")
        if not rows:
            return {"available": False, "reason": "no remaining sample mass"}
        mean, mass = exact_mean(rows, self.dimension)
        return {"available": True, "gradient": mean, "mass": mass}

    def compare_batch_means(self, groups):
        by_sample = {row["sample"]: row for row in self.rows}
        used = set()
        means = []
        for group in groups:
            if not group:
                continue
            if len(set(group)) != len(group) or used.intersection(group):
                raise ValueError("diagnostic partition overlaps")
            if any(sample not in by_sample for sample in group):
                raise ValueError("unknown partition member")
            used.update(group)
            mean, _ = exact_mean([by_sample[sample] for sample in group], self.dimension)
            means.append(mean)
        if used != set(by_sample):
            raise ValueError("diagnostic partition must cover logical members")
        incorrect = [math.fsum(row[i] for row in means)/len(means) for i in range(self.dimension)]
        correct, _ = exact_mean(self.rows, self.dimension)
        return {"transport_average": incorrect, "logical_average": correct,
                "maximum_error": max(abs(a-b) for a, b in zip(incorrect, correct))}
