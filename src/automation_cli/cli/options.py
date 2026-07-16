from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class GlobalOpts:
    endpoint: str
    state_file: Path
    output: str


@dataclass(frozen=True)
class SubmitOpts:
    common: GlobalOpts
    jobs: tuple[dict, ...]
    force: bool = False
    concurrency: int = 4
