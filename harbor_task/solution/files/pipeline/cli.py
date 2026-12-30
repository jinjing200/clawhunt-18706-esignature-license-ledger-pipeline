"""CLI contract: python3 -m pipeline.cli run --input <dir> --out <dir> [--as-of YYYY-MM-DD] [--resume]"""
import argparse
import sys

from .engine import run_pipeline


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
    try:
        run_pipeline(args.input, args.out, as_of=args.as_of, resume=args.resume)
    except Exception as exc:
        sys.stderr.write("pipeline error: %s\n" % exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
