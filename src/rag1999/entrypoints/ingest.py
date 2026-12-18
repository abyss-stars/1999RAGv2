import argparse
from pathlib import Path

from rag1999.bootstrap import initialize

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path)
    args = parser.parse_args()
    print("Archive release:", initialize(args.source))
