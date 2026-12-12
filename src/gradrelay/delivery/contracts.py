import hashlib
import json

def token_for(trajectory, window, evidence, after):
    payload = [trajectory, window, evidence, after]
    data = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode()).hexdigest()

def empty_ledger():
    return {"trajectory": 0, "steps": [], "retired": {}, "debts": []}

def receipt(trajectory, aggregate, before, after, diagnostics):
    token = token_for(trajectory, aggregate["window"], aggregate["evidence"], after)
    return {"token": token, "trajectory": trajectory, "window": aggregate["window"],
            "evidence": aggregate["evidence"], "aggregate": aggregate,
            "before": before, "after": after, "diagnostics": diagnostics}

def validate_ledger(ledger):
    if type(ledger.get("trajectory")) is not int or ledger["trajectory"] < 0:
        raise ValueError("invalid trajectory")
    names = [row["window"] for row in ledger["steps"]]
    if len(set(names)) != len(names):
        raise ValueError("duplicate consumed window")
    for row in ledger["steps"]:
        expected = token_for(row["trajectory"], row["window"], row["evidence"], row["after"])
        if row["token"] != expected:
            raise ValueError("invalid published token")
    return True
