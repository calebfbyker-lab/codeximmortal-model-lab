import hashlib
import json
from pathlib import Path


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2), encoding="utf-8")
    temporary.replace(path)


def sources(manifest, split):
    base = Path(manifest).resolve()
    doc = json.loads(base.read_text(encoding="utf-8"))
    if doc.get("schema_version") != 1 or not doc.get("sources"):
        raise ValueError("Invalid manifest")
    result, seen = [], set()
    hashes = {"train": set(), "validation": set()}
    for row in doc["sources"]:
        for field in ("path", "sha256", "origin", "rights", "reviewed_by", "split"):
            if not row.get(field):
                raise ValueError("Missing provenance: " + field)
        if row.get("approved") is not True or row["split"] not in hashes:
            raise ValueError("Unapproved source or invalid split")
        path = (base.parent / row["path"]).resolve()
        if not path.is_relative_to(base.parent) or path in seen:
            raise ValueError("Path escapes manifest or duplicates source")
        seen.add(path)
        if digest(path) != row["sha256"]:
            raise ValueError("Source hash mismatch")
        path.read_text(encoding="utf-8")
        hashes[row["split"]].add(row["sha256"])
        if row["split"] == split:
            result.append(path)
    if hashes["train"] & hashes["validation"]:
        raise ValueError("Exact train/validation contamination")
    if not result:
        raise ValueError("Missing split: " + split)
    return result
