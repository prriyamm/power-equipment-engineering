"""Read-only scheduled checks. Run only on the bundled public fixtures."""
import argparse
import cProfile
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "calculations"))
from pecalc.cases import Case
from pecalc.datainfo import data_tables
from pecalc.cablebus_design import DesignRequest, design_options


def boundaries(seed):
    rng = random.Random(seed)
    print("Boundary seed", seed)
    for path in sorted((ROOT / "examples").glob("*.json")):
        case = Case.load(path)
        key = dict(bus="current_a", cablebus="current_a", transformer="kva", feeder="voltage_v")[case.module]
        base = case.inputs[key]
        for value in (0, -rng.uniform(.01, 100), float("nan"), float("inf")):
            case.inputs[key] = value
            if case.module == "bus" and value == 0:
                if case.run().loss_w_per_m_per_phase != 0:
                    raise AssertionError("nonzero conductor loss at no load")
                continue
            try:
                case.run()
            except ValueError:
                continue
            raise AssertionError((path.name, key, value))
        for _ in range(5):
            case.inputs[key] = base * rng.uniform(.85, 1.15)
            json.dumps(vars(case.run()), default=vars, allow_nan=False)


def audit():
    print("## Data requiring review")
    for row in data_tables():
        if row["status"] != "VERIFIED":
            print("-", row["file"], row["edition"], row["status"] or "MISSING STATUS")
    print("## Reference reviews")
    for name, spec in json.loads((ROOT / "validation/examples.json").read_text()).items():
        print("-", name, spec["review"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("task", choices=["audit", "profile", "boundaries"])
    p.add_argument("--seed", type=int, default=42)
    args = p.parse_args()
    if args.task == "audit":
        audit()
    elif args.task == "boundaries":
        boundaries(args.seed)
    else:
        profile = cProfile.Profile()
        profile.runcall(design_options, DesignRequest(pareto=True))
        profile.create_stats()
        import pstats
        pstats.Stats(profile).strip_dirs().sort_stats("cumtime").print_stats(20)
