"""Create a separate 100,000-certificate East dataset in a previously unused file."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.db import DEMO_DB, initialize

parser = argparse.ArgumentParser()
parser.add_argument("output", type=Path, nargs="?", default=DEMO_DB.with_name("growth.sqlite"))
args = parser.parse_args()
if args.output.resolve() == DEMO_DB.resolve():
    parser.error("Choose a file separate from the quick-start database")
args.output.parent.mkdir(parents=True, exist_ok=True)
try:
    args.output.touch(exist_ok=False)
except FileExistsError:
    parser.error("Output already exists. Choose a new filename.")
initialize(args.output, large=True)
print(f"Created 100000 East and 2 West certificates at {args.output}")
