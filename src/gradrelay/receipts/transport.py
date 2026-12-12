import hashlib
import json
from .contracts import Sample
from .catalog import Catalog

class TransportBatch:
    def __init__(self, sender, serial, records):
        if not isinstance(sender, str) or not sender:
            raise ValueError("sender identity required")
        if type(serial) is not int or serial < 0:
            raise ValueError("transport serial must be nonnegative")
        if not isinstance(records, list) or len(records) > 100000:
            raise ValueError("invalid transport records")
        self.sender = sender
        self.serial = serial
        self.rows = [Sample.parse(value) for value in records]

    def payload(self):
        return {"sender": self.sender, "serial": self.serial,
                "records": [row.object() for row in self.rows]}

    def digest(self):
        data = json.dumps(self.payload(), sort_keys=True, separators=(",", ":"), allow_nan=False)
        return hashlib.sha256(data.encode()).hexdigest()

    @classmethod
    def parse(cls, value):
        batch = cls(value["sender"], value["serial"], value["records"])
        if value.get("digest", batch.digest()) != batch.digest():
            raise ValueError("transport payload checksum mismatch")
        return batch

    def sealed(self):
        return {**self.payload(), "digest": self.digest()}

    def diagnostics(self):
        catalog = Catalog(row.object() for row in self.rows)
        return {"sender": self.sender, "serial": self.serial,
                "received": len(self.rows), "unique_revisions": len(catalog.export()),
                "masked": sum(not row.valid for row in self.rows),
                "windows": catalog.windows(), "digest": self.digest()}

def receive_batches(existing, ledger, payloads):
    if not isinstance(payloads, list):
        raise ValueError("transport batches must be array")
    catalog = Catalog(existing)
    seen = dict(ledger)
    accepted = 0
    repeated = 0
    for value in payloads:
        batch = TransportBatch.parse(value)
        identity = json.dumps([batch.sender, batch.serial], separators=(",", ":"))
        digest = batch.digest()
        if identity in seen:
            if seen[identity] != digest:
                raise ValueError("transport serial reused with new content")
            repeated += 1
            continue
        for row in batch.rows:
            catalog.insert(row)
        seen[identity] = digest
        accepted += 1
    for window in catalog.windows():
        if len(catalog.dimensions(window)) > 1:
            raise ValueError("transport dimension conflict")
    return catalog.export(), seen, {"accepted_batches": accepted,
                                    "repeated_batches": repeated,
                                    "logical_counts": catalog.counts()}
