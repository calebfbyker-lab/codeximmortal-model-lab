# SAM inference adapter — development status

Standalone SAM product component; no CI/AX identifier. Loopback use only.

## What exists

- `InferenceAdapter` (`src/sam/inference/adapter.py`): validates checkpoint/tokenizer
  configuration and file presence WITHOUT importing torch; defers to `sam.engine.generate`
  (SAM's own checkpoint and locally trained tokenizer) on first use. Enforces lineage
  checks already present in the engine (tokenizer digest match) and bounded generation.
- `POST /api/v1/inference/generate` (prompt ≤ 4096 chars, max_new_tokens 1..256):
  returns `{text, model}` on success; 503 with an actionable detail when unconfigured,
  files missing, or the backend (torch) is unavailable.
- `capabilities.inference` now reflects adapter status instead of a hardcoded value.
- Configuration: `SAM_INFERENCE_CHECKPOINT` and `SAM_INFERENCE_TOKENIZER` (both or neither).

## Executed evidence (2026-10-17, build environment)

6 adapter tests passed WITHOUT torch: unconfigured/half-configured rejection, missing-file
detection, per-file status reporting, prompt and token bounds, and configured-pair status.
Route tests require fastapi and were NOT executed here; the acceptance gate runs them.

## Limitations

- The happy path (actual generation) requires torch and a trained checkpoint and has NOT
  been demonstrated end-to-end through the HTTP route anywhere yet.
- Greedy decoding only, matching the engine; no streaming, sampling, or KV-cache reuse.
- No chat/conversation state yet: generate is stateless; conversations come next.
- A configured checkpoint does NOT establish model capability; quality claims require
  separate evaluation evidence.
- One generation at a time per process (torch is not loaded concurrently).
