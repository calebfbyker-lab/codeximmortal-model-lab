from dataclasses import dataclass

@dataclass(frozen=True)
class ModelConfig:
    vocab_size: int
    context: int = 64
    width: int = 64
    heads: int = 4
    layers: int = 2

    def __post_init__(self):
        if any(v <= 0 for v in (self.vocab_size, self.context, self.width, self.heads, self.layers)):
            raise ValueError("Model dimensions must be positive")
        if self.width % self.heads:
            raise ValueError("width must be divisible by heads")
