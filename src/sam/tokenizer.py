from pathlib import Path
from tokenizers import Tokenizer, models, trainers, pre_tokenizers, decoders
from .data import sources


def train_tokenizer(manifest, output, vocab_size=384):
    if vocab_size < 257:
        raise ValueError("Need at least 257 vocabulary entries")
    tokenizer = Tokenizer(models.BPE(unk_token="[UNK]"))
    tokenizer.pre_tokenizer = pre_tokenizers.ByteLevel(add_prefix_space=False)
    tokenizer.decoder = decoders.ByteLevel()
    tokenizer.train([str(p) for p in sources(manifest, "train")], trainers.BpeTrainer(
        vocab_size=vocab_size, special_tokens=["[UNK]"], show_progress=False,
        initial_alphabet=pre_tokenizers.ByteLevel.alphabet()))
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    tokenizer.save(str(output))
    return tokenizer
