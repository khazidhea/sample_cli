from dataclasses import dataclass, field

from fakecloud import ids


@dataclass
class Instance:
    instance_id: str
    name: str
    state: str = 'running'


@dataclass
class KeyRecord:
    fingerprint: str
    instance: Instance


@dataclass
class Store:
    """In-memory instance store with per-name create ordinals.

    Idempotency keys are durable for the server's lifetime: the key
    and the create commit together, and a replay never consumes the
    name's next ordinal.
    """

    seed: int
    ordinals: dict[str, int] = field(default_factory=dict)
    instances: dict[str, Instance] = field(default_factory=dict)
    keys: dict[str, KeyRecord] = field(default_factory=dict)

    def lookup_key(self, key: str) -> KeyRecord | None:
        return self.keys.get(key)

    def create(self, name: str, key: str, fingerprint: str) -> Instance:
        ordinal = self.ordinals.get(name, 0) + 1
        self.ordinals[name] = ordinal
        instance = Instance(
            instance_id=ids.instance_id(name, self.seed, ordinal),
            name=name,
        )
        self.instances[instance.instance_id] = instance
        self.keys[key] = KeyRecord(fingerprint=fingerprint, instance=instance)
        return instance
