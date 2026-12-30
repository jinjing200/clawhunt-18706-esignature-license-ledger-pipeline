"""CLI entrypoint kept stable across the refactor.

    python3 -m pipeline.cli run --input <dir> --out <dir> [--as-of YYYY-MM-DD] [--resume]

The legacy implementation accepts --as-of / --resume and ignores them.
"""
import argparse
import sys

from .legacy import run_legacy


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m pipeline.cli")
    sub = parser.add_subparsers(dest="cmd")
    run = sub.add_parser("run")
    run.add_argument("--input", required=True)
    run.add_argument("--out", required=True)
    run.add_argument("--as-of", dest="as_of", default=None)
    run.add_argument("--resume", action="store_true")
    args = parser.parse_args(argv)
    if args.cmd != "run":
        parser.print_help()
        return 2
    run_legacy(args.input, args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
