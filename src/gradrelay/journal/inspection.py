import json
from .contracts import unpack, checksum
from .store import Store

class CheckpointInspection:
    def __init__(self, path):
        self.path = path

    def verify(self):
        with Store(self.path) as store:
            revision, state = store.load()
            commits = store.history()
            issues = []
            if state is None:
                if commits:
                    issues.append("commits without checkpoint")
            else:
                expected = list(range(revision+1))
                observed = [row["revision"] for row in commits]
                if expected != observed:
                    issues.append("commit history has gap")
                if not commits or commits[-1]["digest"] != checksum(state):
                    issues.append("head digest differs from commit")
            return {"valid": not issues, "issues": issues, "revision": revision,
                    "commit_count": len(commits), "integrity": store.integrity()}

    def export_text(self):
        with Store(self.path) as store:
            return json.dumps(store.backup(), sort_keys=True, indent=2, allow_nan=False)

    def compare(self, checkpoint):
        incoming_revision, incoming = unpack(checkpoint)
        with Store(self.path) as store:
            revision, current = store.load()
        if current is None:
            return {"same": False, "current_revision": revision,
                    "incoming_revision": incoming_revision, "changed_sections": ["all"]}
        keys = sorted(set(current) | set(incoming))
        changes = [key for key in keys if current.get(key) != incoming.get(key)]
        return {"same": not changes, "current_revision": revision,
                "incoming_revision": incoming_revision, "changed_sections": changes}

    def action_counts(self):
        with Store(self.path) as store:
            history = store.history()
        counts = {}
        for row in history:
            counts[row["action"]] = counts.get(row["action"], 0)+1
        return counts

    def assert_revision(self, expected):
        with Store(self.path) as store:
            observed, _ = store.load()
        if observed != expected:
            raise ValueError("checkpoint revision assertion failed")
        return {"revision": observed, "matches": True}

    def storage_size(self):
        with Store(self.path) as store:
            pages = store.connection.execute("PRAGMA page_count").fetchone()[0]
            size = store.connection.execute("PRAGMA page_size").fetchone()[0]
            free = store.connection.execute("PRAGMA freelist_count").fetchone()[0]
        return {"allocated_bytes": pages*size, "free_bytes": free*size,
                "used_bytes": (pages-free)*size}
