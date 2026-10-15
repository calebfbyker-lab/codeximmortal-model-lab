import torch
from torch import nn


class CausalLM(nn.Module):
    def __init__(self, config):
        super().__init__()
        self.config = config
        self.token = nn.Embedding(config.vocab_size, config.width)
        self.position = nn.Embedding(config.context, config.width)
        self.blocks = nn.ModuleList([nn.TransformerEncoderLayer(
            config.width, config.heads, 4 * config.width, dropout=0.0,
            activation="gelu", batch_first=True, norm_first=True)
            for _ in range(config.layers)])
        self.norm = nn.LayerNorm(config.width)
        self.head = nn.Linear(config.width, config.vocab_size, bias=False)
        self.head.weight = self.token.weight

    def forward(self, ids):
        length = ids.shape[1]
        if not 0 < length <= self.config.context:
            raise ValueError("Invalid context length")
        x = self.token(ids) + self.position(torch.arange(length, device=ids.device))
        mask = torch.ones(length, length, dtype=torch.bool, device=ids.device).triu(1)
        for block in self.blocks:
            x = block(x, src_mask=mask)
        return self.head(self.norm(x))
