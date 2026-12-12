from dataclasses import dataclass, asdict

@dataclass(frozen=True)
class Window:
    name: str
    sequence: int
    members: tuple
    dimension: int

    @classmethod
    def parse(cls, value):
        if not isinstance(value, dict):
            raise ValueError("window must be an object")
        name = value.get("name")
        sequence = value.get("sequence")
        dimension = value.get("dimension")
        members = value.get("members")
        if not isinstance(name, str) or not name:
            raise ValueError("window name required")
        if type(sequence) is not int or sequence < 0:
            raise ValueError("sequence must be nonnegative")
        if type(dimension) is not int or not 1 <= dimension <= 256:
            raise ValueError("invalid dimension")
        if not isinstance(members, list) or not members:
            raise ValueError("nonempty logical membership required")
        if any(not isinstance(x, str) or not x for x in members):
            raise ValueError("members must be strings")
        if len(set(members)) != len(members):
            raise ValueError("duplicate logical member")
        return cls(name, sequence, tuple(sorted(members)), dimension)

    def object(self):
        value = asdict(self)
        value["members"] = list(self.members)
        return value
