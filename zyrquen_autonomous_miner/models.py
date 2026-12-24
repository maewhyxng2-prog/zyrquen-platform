from dataclasses import dataclass, asdict
from enum import Enum
import hashlib
import json


class Status(str, Enum):
    VERIFIED = "VERIFIED"
    FAILED = "FAILED"
    UNVERIFIED = "UNVERIFIED"


@dataclass(frozen=True)
class Candidate:
    candidate_id: str
    commit: str
    parent: str
    subject: str
    changed_files: tuple[str, ...]
    status: str = Status.UNVERIFIED.value
    refs: tuple[str, ...] = ()

    @classmethod
    def create(cls, commit, parent, subject, changed_files, refs=()):
        files = tuple(sorted(set(changed_files)))
        raw = json.dumps(
            [commit, parent, subject, files],
            ensure_ascii=False,
            separators=(",", ":"),
        )
        candidate_id = hashlib.sha256(raw.encode()).hexdigest()
        return cls(candidate_id, commit, parent, subject, files, refs=tuple(sorted(set(refs))))

    def to_dict(self):
        result = asdict(self)
        result["changed_files"] = list(self.changed_files)
        result["refs"] = list(self.refs)
        return result
