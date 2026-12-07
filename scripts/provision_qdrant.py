"""Provision and probe Qdrant for a trusted, finalized release directory."""

import argparse
from pathlib import Path

from itlr import config
from itlr.indexv2 import engine_probe


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path, nargs="?",
                        help="Artifact directory under versions/ (default: current release)")
    args = parser.parse_args()
    result = engine_probe(args.release or config.current_dir(), provision_qdrant=True)
    print(result["msg"])
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
