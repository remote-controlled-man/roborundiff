"""Experimental portable JSONL exporters for existing evaluation artifacts."""

import argparse
import json
from pathlib import Path

from roborundiff.adapters import openpi, robotuse


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("openpi", "robotuse"))
    parser.add_argument("input", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, help="Actual OpenPI client seed (required for logs)")
    args = parser.parse_args()
    try:
        if args.kind == "openpi":
            if args.seed is None or args.seed < 0:
                parser.error("OpenPI requires --seed from the client configuration")
            rows = list(openpi(args.input, args.seed))
        else:
            if args.seed is not None:
                parser.error("RobotUse already records its seed")
            rows = list(robotuse(args.input))
        if not rows or len({r["case_id"] for r in rows}) != len(rows):
            raise ValueError("empty run or duplicate case IDs")
        with args.out.open("x", encoding="utf-8") as stream:
            for row in rows:
                print(json.dumps(row, ensure_ascii=False), file=stream)
    except (TypeError, ValueError, OSError) as e:
        parser.error(str(e))


if __name__ == "__main__":
    main()
