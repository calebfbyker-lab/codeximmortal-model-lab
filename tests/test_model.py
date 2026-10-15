from pathlib import Path
import pytest

torch = pytest.importorskip("torch")
from sam.config import ModelConfig
from sam.model import CausalLM
from sam.engine import train, generate
from sam.tokenizer import train_tokenizer

ROOT = Path(__file__).resolve().parents[1]


def test_causal():
    torch.manual_seed(7)
    model = CausalLM(ModelConfig(32, context=8, width=16, heads=2, layers=1)).eval()
    a, b = torch.tensor([[1, 2, 3, 4]]), torch.tensor([[1, 2, 8, 9]])
    assert torch.allclose(model(a)[:, :2], model(b)[:, :2], atol=1e-6)


def test_exact_resume(tmp_path):
    manifest = ROOT / "examples/manifest.json"
    tok = tmp_path / "tokenizer.json"
    train_tokenizer(manifest, tok)
    full, part, resumed = (tmp_path / name for name in ("full.pt", "part.pt", "resumed.pt"))
    train(manifest, tok, full, 2)
    train(manifest, tok, part, 1)
    train(manifest, tok, resumed, 1, part)
    a = torch.load(full, weights_only=True)
    b = torch.load(resumed, weights_only=True)
    assert all(torch.equal(a["model"][key], b["model"][key]) for key in a["model"])
    assert isinstance(generate(full, tok, "def ", 2), str)
