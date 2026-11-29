# CodexImmortal Products — CodexImmortal Model Lab

CIML 0.2.0 is a standalone from-scratch model research scaffold, not a trained coding agent.
No CI/AX identifier. No hosted-model API, downloaded weights, API keys, or cloud fallback.
Open-source libraries are required; offline dependency packaging is not yet validated.

## Bounded agentic automation

`sam automate` observes controller state, trains a candidate, measures separate validation
loss, selects an improved candidate, and journals the outcome. A failed run leaves the last
selected checkpoint intact. Reinvoke to continue from it. The first candidate establishes the
baseline; subsequent candidates require strictly lower validation loss to replace it.
Selection is local checkpoint selection, not deployment or proof of general coding improvement.
Validation is used for selection, so an untouched final evaluation set is still needed.

`sam repair` proposes trailing-whitespace/newline normalization in a separate directory.
It requires Python AST equivalence, never overwrites the source, and executes no candidate code.
This is a deterministic repair tool, not learned bug fixing or unrestricted self-modification.
No generated-code execution, shell tool, privilege changes, or automatic source merging exists.

## Windows PowerShell

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
python -m pytest -q
sam validate-data examples/manifest.json
sam train-tokenizer examples/manifest.json runs/tokenizer.json
sam train examples/manifest.json runs/tokenizer.json runs/pilot.pt --steps 10
sam automate examples/manifest.json runs/tokenizer.json runs/controller --cycles 2 --steps 10
sam generate runs/pilot.pt runs/tokenizer.json "def " --count 16
sam repair src/sam/config.py runs/repair
```

If activation is unavailable, replace `sam` with `.venv\Scripts\python.exe -m sam.cli`.
Linux: use a Python 3.10+ venv and `source .venv/bin/activate`.
Initial dependency installation can require networking; required model execution uses no service.

## Model and data

The pilot is a tiny dense decoder with 2 layers, width 64, context 64, learned positions,
tied embeddings, and random initialization. CPU training uses AdamW, clipped gradients,
deterministic windows, and atomic checkpoint replacement. Checkpoints contain optimizer,
RNG, step, configuration, and data/tokenizer hashes. Only load trusted checkpoints.
Training and validation are synthetic arithmetic fixtures, not realistic capability evidence.
Byte BPE is trained only on the train split. Manifest approvals are declarations, not legal review.
The validator detects exact duplicates across splits, not semantic or repository-family leakage.

## Limitations

This is intentionally not an unrestricted autonomous self-improver. No training/capability claims
are made without executed evidence. Restartability is not automatic fault diagnosis; fatal errors
stop the controller. Hard-kill recovery can leave `.controller.lock`: verify no controller is running
before removing that stale lock. Keep workspaces private and use one controller per workspace.
No protection against a malicious concurrent filesystem writer is claimed.

Dependency ranges are not a lockfile. Model execution, Windows compatibility, and offline cold
start require target-machine validation. See docs/VALIDATION.md, docs/STATUS.md, docs/OFFLINE.md.
No open-source license is granted; dependency licenses remain their own.
