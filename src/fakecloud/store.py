from dataclasses import dataclass, field

from fakecloud import ids


@dataclass
class Instance:
    instance_id: str
    name: str
    state: str = 'running'


@dataclass
class Store:
    """In-memory instance store with per-name create ordinals."""

    seed: int
    ordinals: dict[str, int] = field(default_factory=dict)
    instances: dict[str, Instance] = field(default_factory=dict)

    def create(self, name: str) -> Instance:
        ordinal = self.ordinals.get(name, 0) + 1
        self.ordinals[name] = ordinal
        instance = Instance(
            instance_id=ids.instance_id(name, self.seed, ordinal),
            name=name,
        )
        self.instances[instance.instance_id] = instance
        return instance
