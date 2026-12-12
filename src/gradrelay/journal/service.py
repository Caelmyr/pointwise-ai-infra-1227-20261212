from .store import Store
from .contracts import checksum, unpack

def mutate(path, action, callback, expected=None):
    with Store(path) as store:
        with store.transaction():
            revision, state = store.load()
            if expected is not None and expected != revision:
                raise ValueError("stale client revision")
            new_state, result = callback(state)
            updated = store.save(revision, new_state, action)
        return {"revision": updated, "result": result}

def read(path):
    with Store(path) as store:
        revision, state = store.load()
        return {"revision": revision, "state": state}

def history(path):
    with Store(path) as store:
        return store.history()

def health(path):
    with Store(path) as store:
        return store.integrity()

def export(path):
    with Store(path) as store:
        return store.backup()

def restore_new(path, checkpoint):
    _, state = unpack(checkpoint)
    with Store(path) as store:
        with store.transaction():
            revision, old = store.load()
            if old is not None:
                raise ValueError("restore requires empty store")
            store.save(revision, state, "restore")
    return {"checksum": checksum(state)}

def inspect_checkpoint(path):
    from .inspection import CheckpointInspection
    probe = CheckpointInspection(path)
    return {"verification": probe.verify(), "actions": probe.action_counts(),
            "storage": probe.storage_size()}
