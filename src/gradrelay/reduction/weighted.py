import math
from fractions import Fraction
from .contracts import Aggregate
from gradrelay.receipts.service import selected, evidence
from gradrelay.windows.service import check

def exact_mean(rows, dimension):
    mass = sum((Fraction.from_float(row["weight"]) for row in rows), Fraction())
    if mass <= 0:
        raise ValueError("no effective sample mass")
    gradient = []
    for coordinate in range(dimension):
        numerator = sum((Fraction.from_float(row["weight"]) *
                         Fraction.from_float(row["gradient"][coordinate])
                         for row in rows), Fraction())
        value = float(numerator / mass)
        if not math.isfinite(value):
            raise ValueError("mean outside supported numeric range")
        gradient.append(value)
    converted_mass = float(mass)
    if not math.isfinite(converted_mass):
        raise ValueError("sample mass outside supported range")
    return gradient, converted_mass

def reduce_window(records, definitions, name):
    rows = selected(records, name)
    readiness = check(definitions, name, rows)
    if not readiness["ready"]:
        raise ValueError("missing logical samples: " + ",".join(readiness["missing"]))
    valid = [row for row in rows if row["valid"]]
    if not valid:
        raise ValueError("empty effective window")
    gradient, mass = exact_mean(valid, len(valid[0]["gradient"]))
    proof = evidence(records, name)
    return Aggregate(name, tuple(gradient), mass, len(valid), proof["fingerprint"])

def transport_mean(batches):
    means = []
    for rows in batches:
        valid = [row for row in rows if row["valid"]]
        if valid:
            mean, _ = exact_mean(valid, len(valid[0]["gradient"]))
            means.append(mean)
    if not means:
        raise ValueError("empty transport")
    dimension = len(means[0])
    return [math.fsum(row[i] for row in means)/len(means) for i in range(dimension)]
