import argparse
import json


def main():
    parser = argparse.ArgumentParser(description="SAM bounded local research")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("validate-data")
    p.add_argument("manifest")
    p = sub.add_parser("train-tokenizer")
    p.add_argument("manifest"); p.add_argument("output")
    for name in ("train", "automate"):
        p = sub.add_parser(name)
        p.add_argument("manifest"); p.add_argument("tokenizer"); p.add_argument("output")
        p.add_argument("--steps", type=int, default=10)
        if name == "train":
            p.add_argument("--resume")
        else:
            p.add_argument("--cycles", type=int, default=2)
    p = sub.add_parser("repair")
    p.add_argument("source"); p.add_argument("workspace")
    p = sub.add_parser("generate")
    p.add_argument("checkpoint"); p.add_argument("tokenizer"); p.add_argument("prompt")
    p.add_argument("--count", type=int, default=32)
    a = parser.parse_args()
    from . import engine
    if a.command == "validate-data":
        from .data import sources
        print({s: len(sources(a.manifest, s)) for s in ("train", "validation")})
    elif a.command == "train-tokenizer":
        from .tokenizer import train_tokenizer
        train_tokenizer(a.manifest, a.output)
    elif a.command == "train":
        print(engine.train(a.manifest, a.tokenizer, a.output, a.steps, a.resume))
    elif a.command == "automate":
        print(json.dumps(engine.automate(a.manifest, a.tokenizer, a.output, a.cycles, a.steps)))
    elif a.command == "repair":
        print(json.dumps(engine.propose_repair(a.source, a.workspace)))
    else:
        print(engine.generate(a.checkpoint, a.tokenizer, a.prompt, a.count))


if __name__ == "__main__":
    main()
