from .contracts import Window
from .planner import Plan

def define(existing, value):
    plan = Plan(existing)
    changed = plan.add(Window.parse(value))
    return plan.export(), {"created": changed, "name": value["name"]}

def check(existing, name, rows):
    return Plan(existing).readiness(name, rows)

def ordered(existing):
    return Plan(existing).export()

def suffix(existing, name):
    return Plan(existing).suffix(name)

def next_window(existing, consumed):
    used = set(consumed)
    for window in Plan(existing).ordered():
        if window.name not in used:
            return window.name
    return None

def manifest(existing):
    plan = Plan(existing)
    windows = plan.ordered()
    return {"count": len(windows), "samples": sum(len(w.members) for w in windows),
            "sequences": [w.sequence for w in windows],
            "dimensions": sorted({w.dimension for w in windows}),
            "names": [w.name for w in windows]}

def validate_consumed(existing, consumed):
    names = [w.name for w in Plan(existing).ordered()]
    if names[:len(consumed)] != list(consumed):
        raise ValueError("consumption must be a contiguous plan prefix")
    return True

def coverage_report(definitions, records, dimension):
    from .coverage import Coverage
    coverage = Coverage(definitions, records)
    coverage.validate_training_dimension(dimension)
    return {"windows": coverage.report(), "prefix": coverage.ready_prefix(),
            "pending": coverage.pending_members(), "frontier": coverage.revision_frontier(),
            "unknown_windows": coverage.unknown_windows()}
