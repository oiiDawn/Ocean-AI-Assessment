"""Create a separate 100,000-certificate East dataset in a previously unused file."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.db import initialize

parser = argparse.ArgumentParser()
parser.add_argument("output", type=Path)
args = parser.parse_args()
args.output.parent.mkdir(parents=True, exist_ok=True)
with args.output.open("xb"):
    pass
initialize(args.output, large=True)
print(f"Created 100000 East and 2 West certificates at {args.output}")
