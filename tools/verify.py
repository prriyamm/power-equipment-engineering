"""Run the same checks locally and in CI, from any working directory."""
import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(*args, cwd=ROOT):
    print("+", *args, flush=True)
    subprocess.run([sys.executable, *args], cwd=cwd, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--all", action="store_true", help="include the desktop and consistency matrix")
    parser.add_argument("--desktop", action="store_true", help="only desktop and consistency checks")
    args = parser.parse_args()
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    if not args.desktop:
        run("-m", "unittest", "discover", "-s", "tests", cwd=ROOT / "calculations")
    run("app/main.py", "--selftest")
    if args.all or args.desktop:
        run("-m", "pytest", "-q", "app/tests")
        run("tools/validate_cases.py")
        run("tools/maintenance.py", "boundaries")
