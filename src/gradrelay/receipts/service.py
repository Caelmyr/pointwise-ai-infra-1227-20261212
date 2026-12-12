from .contracts import Sample
from .catalog import Catalog

def ingest(existing, incoming):
    if not isinstance(incoming, list) or len(incoming) > 100000:
        raise ValueError("records must be a bounded array")
    parsed = [Sample.parse(item) for item in incoming]
    catalog = Catalog(existing)
    inserted = 0
    for row in parsed:
        inserted += catalog.insert(row)
    for window in catalog.windows():
        if len(catalog.dimensions(window)) > 1:
            raise ValueError("mixed gradient dimensions in window")
    return catalog.export(), {"inserted": inserted, "duplicates": len(parsed)-inserted}

def selected(existing, window):
    catalog = Catalog(existing)
    return [row.object() for row in catalog.latest(window)]

def evidence(existing, window):
    catalog = Catalog(existing)
    rows = catalog.latest(window)
    return {"window": window, "fingerprint": catalog.fingerprint(window),
            "valid": sum(row.valid for row in rows),
            "masked": sum(not row.valid for row in rows),
            "revisions": {row.sample: row.revision for row in rows}}

def inspect(existing, window, sample=None):
    catalog = Catalog(existing)
    if sample is not None:
        return catalog.history(window, sample)
    return {"counts": catalog.counts(), "dimensions": catalog.dimensions(window),
            "evidence": evidence(existing, window)}

def transport_receive(existing, ledger, batches):
    from .transport import receive_batches
    return receive_batches(existing, ledger, batches)

def transport_seal(sender, serial, records):
    from .transport import TransportBatch
    return TransportBatch(sender, serial, records).sealed()
