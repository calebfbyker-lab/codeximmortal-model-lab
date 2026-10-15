# Offline plan — unverified

Use a connected preparation machine matching the target OS/Python/architecture:

```text
python -m pip wheel ".[dev]" --wheel-dir wheelhouse
python -m pip freeze > resolved-environment.txt
```

Review and archive licenses, package hashes, OS/runtime requirements, source revision, and wheels.
Transfer using trusted media. In a fresh offline venv:

```text
python -m pip install --no-index --find-links wheelhouse codeximmortal-sam
python -m pytest -q
```

Run pytest from the matching source checkout. Verify cold start, tokenizer, training, exact resume,
generation and controller with networking unavailable. Save outputs and target hardware details.
No air-gap acceptance, pinned dependency lock, or complete SBOM is claimed by this commit.
