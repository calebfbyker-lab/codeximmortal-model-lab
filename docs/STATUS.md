# Status

Standalone SAM product; no registry identifier; research-only.
Implemented: local byte BPE, random-init causal transformer, CPU training/resume, local generation,
manifest checks, bounded candidate-training controller, validation-loss checkpoint selection,
failure journaling, and AST-equivalent formatting repair proposals in separate workspaces.
Controller decisions are deterministic orchestration, not a trained agent policy.

Not implemented: learned patch generation, functional bug fixing, isolated code execution,
SFT, DPO, calibrated decisions, RL, production data review, PII/secret scanning, near-deduplication,
independent final benchmarks, full lineage/source revision, SBOM/lockfile, GPU/distributed training,
watchdog restart service, automatic stale-lock recovery, deployment promotion, checkpoint signatures.

Self-improvement means candidate training plus measured selection, not a guarantee of better coding.
Next: run all tests on the target machine, benchmark resources, create reviewed task families and
immutable final evaluation data, then implement isolated patch verification before learned repairs.
