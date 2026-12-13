"""A tiny CLI with sub-commands, like `git commit` / `git status`."""

import argparse
import sys


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="demo")
    sub = parser.add_subparsers(dest="cmd", required=True)  # `required`: no sub-command = error

    hello = sub.add_parser("hello")
    hello.add_argument("name")  # positional, like <KEY>
    hello.add_argument("--by", default="me")  # optional flag, with a default

    sub.add_parser("status")

    args = parser.parse_args(argv)
    if args.cmd == "hello":
        print(f"hello {args.name}, from {args.by}")
        return 0
    print("all good")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))  # the number becomes the shell's exit code
