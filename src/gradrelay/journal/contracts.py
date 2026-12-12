import hashlib
import json

SCHEMA = 1

def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)

def checksum(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()

def envelope(revision, state):
    if type(revision) is not int or revision < 0:
        raise ValueError("invalid checkpoint revision")
    return {"schema": SCHEMA, "revision": revision, "state": state,
            "checksum": checksum(state)}

def unpack(value):
    if not isinstance(value, dict) or value.get("schema") != SCHEMA:
        raise ValueError("unsupported checkpoint schema")
    revision = value.get("revision")
    if type(revision) is not int or revision < 0:
        raise ValueError("invalid checkpoint revision")
    state = value.get("state")
    if checksum(state) != value.get("checksum"):
        raise ValueError("checkpoint checksum mismatch")
    return revision, state
