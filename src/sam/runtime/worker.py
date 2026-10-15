"""Private bootstrap: waits for job assignment before importing trusted handlers."""
import importlib
import json
from pathlib import Path
import sys

LIMIT = 262144


def main():
    if sys.stdin.buffer.read(2) != b"GO":
        return
    payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    output = Path(payload["output"])
    try:
        module, function = payload["handler"].split(":")
        result = getattr(importlib.import_module(module), function)(payload["input"])
        data = json.dumps({"ok": True, "value": result}, allow_nan=False).encode()
        if len(data) > LIMIT:
            raise ValueError("Result too large")
    except Exception as error:
        data = json.dumps({"ok": False, "error_type": type(error).__name__}).encode()
    temp = output.with_suffix(".tmp")
    temp.write_bytes(data); temp.replace(output)


if __name__ == "__main__":
    main()
