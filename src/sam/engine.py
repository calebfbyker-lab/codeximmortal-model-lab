"""Bounded training controller and non-executing repair proposal tool."""
import ast
import json
import math
from pathlib import Path
from .data import sources, digest, atomic_json


def propose_repair(source, workspace):
    source, workspace = Path(source).resolve(), Path(workspace).resolve()
    if source.suffix != ".py" or source.stat().st_size > 1_000_000:
        raise ValueError("Expected Python source <= 1MB")
    workspace.mkdir(parents=True, exist_ok=True)
    target = workspace / source.name
    if target == source:
        raise ValueError("Repair must not overwrite original")
    text = source.read_text(encoding="utf-8")
    before = ast.dump(ast.parse(text), include_attributes=False)
    repaired = "\n".join(line.rstrip() for line in text.splitlines()) + "\n"
    if ast.dump(ast.parse(repaired), include_attributes=False) != before:
        raise ValueError("Repair changed AST")
    target.write_text(repaired, encoding="utf-8", newline="\n")
    report = {"source_sha256": digest(source), "candidate_sha256": digest(target),
              "changed": text != repaired, "verification": "AST equivalence only", "executed": False}
    atomic_json(workspace / "repair.json", report)
    return report


def load_stack():
    import torch
    from tokenizers import Tokenizer
    from .config import ModelConfig
    from .model import CausalLM
    return torch, Tokenizer, ModelConfig, CausalLM


def dataset(manifest, tokenizer, split, context, torch):
    windows = []
    for path in sources(manifest, split):
        ids = tokenizer.encode(path.read_text(encoding="utf-8")).ids
        for start in range(0, len(ids) - context, context):
            windows.append(torch.tensor(ids[start:start + context + 1], dtype=torch.long))
    if not windows:
        raise ValueError("Split has no full training windows")
    return windows


def train(manifest, tokenizer_path, output, steps=10, resume=None):
    torch, Tokenizer, ModelConfig, CausalLM = load_stack()
    if not 1 <= steps <= 10000:
        raise ValueError("steps must be 1..10000")
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    torch.manual_seed(7)
    tok = Tokenizer.from_file(str(tokenizer_path))
    config = ModelConfig(tok.get_vocab_size())
    from dataclasses import asdict
    lineage = {"manifest": digest(manifest), "tokenizer": digest(tokenizer_path),
               "train": [digest(p) for p in sources(manifest, "train")],
               "validation": [digest(p) for p in sources(manifest, "validation")]}
    data = dataset(manifest, tok, "train", config.context, torch)
    validation = dataset(manifest, tok, "validation", config.context, torch)
    model = CausalLM(config)
    optimizer = torch.optim.AdamW(model.parameters(), lr=3e-4)
    start = 0
    if resume:
        state = torch.load(resume, map_location="cpu", weights_only=True)
        if state["lineage"] != lineage or state["config"] != asdict(config):
            raise ValueError("Resume lineage mismatch")
        model.load_state_dict(state["model"])
        optimizer.load_state_dict(state["optimizer"])
        start = state["step"]
        torch.set_rng_state(state["rng"])
    def loss(window):
        return torch.nn.functional.cross_entropy(
            model(window[:-1].unsqueeze(0)).reshape(-1, config.vocab_size), window[1:])
    model.train()
    for step in range(start, start + steps):
        value = loss(data[step % len(data)])
        if not torch.isfinite(value):
            raise RuntimeError("Nonfinite training loss")
        optimizer.zero_grad(set_to_none=True)
        value.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0, error_if_nonfinite=True)
        optimizer.step()
    model.eval()
    with torch.no_grad():
        score = sum(float(loss(w)) for w in validation) / len(validation)
    if not math.isfinite(score):
        raise RuntimeError("Nonfinite validation loss")
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    state = {"config": asdict(config), "lineage": lineage, "model": model.state_dict(),
             "optimizer": optimizer.state_dict(), "step": start + steps, "rng": torch.get_rng_state(),
             "validation_loss": score, "torch_version": str(torch.__version__)}
    temporary = output.with_suffix(".tmp")
    torch.save(state, temporary)
    temporary.replace(output)
    return score


def automate(manifest, tokenizer, workspace, cycles=2, steps=10):
    if not 1 <= cycles <= 20:
        raise ValueError("cycles must be 1..20")
    root = Path(workspace)
    root.mkdir(parents=True, exist_ok=True)
    # A dedicated directory is a single-controller resource; concurrent runs fail closed.
    lock = root / ".controller.lock"
    with lock.open("x"):
        pass
    try:
        state_path = root / "controller.json"
        state = json.loads(state_path.read_text()) if state_path.exists() else {
            "best": None, "best_loss": None, "events": []}
        if state["best"]:
            candidate = (root / state["best"]).resolve()
            if not candidate.is_relative_to(root.resolve()) or not candidate.is_file():
                raise ValueError("Invalid selected checkpoint")
        for _ in range(cycles):
            name = f"candidate-{len(state['events']):04d}.pt"
            try:
                score = train(manifest, tokenizer, root / name, steps,
                              root / state["best"] if state["best"] else None)
                selected = state["best_loss"] is None or score < state["best_loss"]
                if selected:
                    state["best"], state["best_loss"] = name, score
                state["events"].append({"candidate": name, "loss": score, "selected": selected})
            except (RuntimeError, OSError) as error:
                state["events"].append({"candidate": name, "error": str(error), "selected": False})
                atomic_json(state_path, state)
                raise  # Fail closed; next invocation resumes from last selected checkpoint.
            atomic_json(state_path, state)
        return state
    finally:
        lock.unlink()


def generate(checkpoint, tokenizer, prompt, count=32):
    torch, Tokenizer, ModelConfig, CausalLM = load_stack()
    if not 1 <= count <= 1024:
        raise ValueError("count must be 1..1024")
    state = torch.load(checkpoint, map_location="cpu", weights_only=True)
    if digest(tokenizer) != state["lineage"]["tokenizer"]:
        raise ValueError("Tokenizer mismatch")
    tok = Tokenizer.from_file(str(tokenizer))
    model = CausalLM(ModelConfig(**state["config"]))
    model.load_state_dict(state["model"])
    model.eval()
    ids = tok.encode(prompt).ids
    if not ids:
        raise ValueError("Empty prompt")
    with torch.no_grad():
        for _ in range(count):
            x = torch.tensor([ids[-model.config.context:]], dtype=torch.long)
            ids.append(int(model(x)[0, -1].argmax()))
    return tok.decode(ids)
