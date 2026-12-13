import sys
from importlib.metadata import version


def main() -> None:
    # version() reads the INSTALLED package's metadata, so it only works after install.
    print(f"hello-adlc {version('hello-adlc')}, args={sys.argv[1:]}")
