import random
from .weighted import reduce_window
from .contracts import Aggregate
from gradrelay.receipts.service import ingest

def calculate(records, definitions, name):
    return reduce_window(records, definitions, name).object()

def validate(value):
    return Aggregate.parse(value).object()

def compare(left, right, tolerance=1e-12):
    a = Aggregate.parse(left)
    b = Aggregate.parse(right)
    if len(a.gradient) != len(b.gradient):
        return {"equal": False, "reason": "dimension"}
    error = max(abs(x-y) for x, y in zip(a.gradient, b.gradient))
    return {"equal": a.evidence == b.evidence and error <= tolerance,
            "maximum_error": error, "same_evidence": a.evidence == b.evidence}

def partition_probe(records, definitions, name, seed=17):
    expected = calculate(records, definitions, name)
    shuffled = list(records)
    random.Random(seed).shuffle(shuffled)
    reports = []
    for size in (1, 2, 3, 7):
        collected = []
        for offset in range(0, len(shuffled), size):
            collected, _ = ingest(collected, shuffled[offset:offset+size])
        observed = calculate(collected, definitions, name)
        reports.append({"size": size, **compare(expected, observed)})
    return {"passed": all(row["equal"] for row in reports), "partitions": reports}

def diagnostics(records, window, groups=None):
    from .diagnostics import GradientDiagnostics
    probe = GradientDiagnostics(records, window)
    report = probe.report()
    if groups is not None:
        report["partition_bias"] = probe.compare_batch_means(groups)
    return report
