import json
from pathlib import Path
import pytest
from sam.data import sources
from sam.config import ModelConfig
from sam.tokenizer import train_tokenizer
from sam import engine

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "examples/manifest.json"


def test_manifest():
    assert len(sources(MANIFEST, "train")) == 1
    assert len(sources(MANIFEST, "validation")) == 1


def test_bad_hash(tmp_path):
    doc = json.loads(MANIFEST.read_text())
    for row in doc["sources"]:
        (tmp_path / row["path"]).write_text("tampered")
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="hash mismatch"):
        sources(path, "train")


def test_escape(tmp_path):
    doc = json.loads(MANIFEST.read_text())
    doc["sources"][0]["path"] = "../escaped.txt"
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="escapes"):
        sources(path, "train")


def test_unapproved(tmp_path):
    doc = json.loads(MANIFEST.read_text())
    doc["sources"][0]["approved"] = False
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="Unapproved"):
        sources(path, "train")


def test_config():
    with pytest.raises(ValueError):
        ModelConfig(384, width=63)


def test_tokenizer(tmp_path):
    tok = train_tokenizer(MANIFEST, tmp_path / "tok.json")
    text = "def f():\n    return 'café 🚀'"
    assert tok.decode(tok.encode(text).ids) == text


def test_repair(tmp_path):
    source = tmp_path / "original.py"
    source.write_text("x = 1  \n")
    report = engine.propose_repair(source, tmp_path / "candidate")
    assert report["changed"] and not report["executed"]
    assert source.read_text() == "x = 1  \n"
    assert (tmp_path / "candidate/original.py").read_text() == "x = 1\n"


def test_semantic_repair_rejected(tmp_path):
    source = tmp_path / "original.py"
    source.write_text('x = """a  \nb"""\n')
    with pytest.raises(ValueError, match="changed AST"):
        engine.propose_repair(source, tmp_path / "candidate")


def test_selection_and_resume(tmp_path, monkeypatch):
    calls = []
    scores = iter([2.0, 3.0, 1.0])
    def fake_train(manifest, tokenizer, output, steps, resume):
        calls.append(resume)
        Path(output).write_text("mock checkpoint")
        return next(scores)
    monkeypatch.setattr(engine, "train", fake_train)
    a = engine.automate("unused", "unused", tmp_path, 2, 1)
    assert a["best"] == "candidate-0000.pt"
    b = engine.automate("unused", "unused", tmp_path, 1, 1)
    assert b["best"] == "candidate-0002.pt"
    assert calls[-1] == tmp_path / "candidate-0000.pt"
    assert not (tmp_path / ".controller.lock").exists()


def test_failure_preserves_selection(tmp_path, monkeypatch):
    def fail(*args):
        raise RuntimeError("simulated failure")
    monkeypatch.setattr(engine, "train", fail)
    with pytest.raises(RuntimeError):
        engine.automate("unused", "unused", tmp_path, 1, 1)
    state = json.loads((tmp_path / "controller.json").read_text())
    assert state["best"] is None
    assert not state["events"][0]["selected"]
    assert not (tmp_path / ".controller.lock").exists()
