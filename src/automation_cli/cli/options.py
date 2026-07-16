from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class GlobalOpts:
    endpoint: str
    state_file: Path
    output: str


@dataclass(frozen=True)
class InlineJob:
    name: str
    type: str
    region: str
    image: str

    def payload(self) -> dict[str, str]:
        return {
            'name': self.name,
            'type': self.type,
            'region': self.region,
            'image': self.image,
        }


@dataclass(frozen=True)
class SubmitOpts:
    common: GlobalOpts
    inline: InlineJob | None
