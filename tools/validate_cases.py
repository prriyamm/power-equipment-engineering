"""Synthetic consistency checks. No engineering approval is implied."""
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "calculations"))
from pecalc.cases import Case
from pecalc.datainfo import engine_stamp
from pecalc.regression import examples


def checks():
    for file in sorted((ROOT / "examples").glob("*.json")):
        c = Case.load(file)
        for i in range(25):
            if c.module == "feeder":
                c.inputs["length_m"] = 5 + i
                r = c.run().recommended
                yield c, "drop %", r.vd_pct, r.vd_v / c.inputs["voltage_v"] * 100, .007
            elif c.module == "bus":
                span = c.inputs["support_span_m"] = .3 + i * .025
                c.inputs["support_condition"] = "pinned"
                r = c.run()
                yield c, "pinned reaction N", r.support_load_n, r.peak_force_n_per_m * span / 2, .08
            elif c.module == "transformer":
                c.inputs["kva"] = 1000 + i * 25
                r = c.run()
                watts = 1000 * r.input.kva * r.input.power_factor
                losses = r.losses["no_load_w"] + r.losses["load_loss_w"]
                yield c, "full load efficiency %", r.performance["efficiency_pct"]["100%"], 100/(1+losses/watts), .0006
            elif c.module == "cablebus":
                c.inputs["fault_ka"] = None
                if i == 0:
                    c.inputs["length_m"] = 100
                    reference = c.run().conductor_loss_w
                length = c.inputs["length_m"] = 10 + i * 3
                yield c, "conductor loss W", c.run().conductor_loss_w, reference * length / 100, .1


def main():
    rows = []
    for case, metric, actual, expected, tolerance in checks():
        rows.append(dict(module=case.module, inputs=case.inputs.copy(), options=case.options, metric=metric,
                         actual=actual, expected=expected, tolerance=tolerance,
                         ok=math.isclose(actual, expected, abs_tol=tolerance, rel_tol=0)))
    outcomes = list(examples(ROOT))
    out = ROOT / "build"
    out.mkdir(exist_ok=True)
    (out / "validation.json").write_text(json.dumps(dict(engine=engine_stamp(), examples=outcomes,
        consistency=rows, review="pending"), indent=2, allow_nan=False))
    summary = ["# Regression and consistency checks", "", "Engineering review pending.", "",
               "| Module | Matched | Total |", "|---|---:|---:|"]
    ok = all(row[2] for row in outcomes)
    for module in ("bus", "cablebus", "feeder", "transformer"):
        subset = [r for r in rows if r["module"] == module]
        matched = sum(r["ok"] for r in subset)
        ok &= matched == len(subset) == 25
        summary.append(f"| {module} | {matched} | {len(subset)} |")
    summary.extend(f"\n- {name} — {detail}" for name, detail, _ in outcomes)
    (out / "validation.md").write_text("\n".join(summary), encoding="utf-8")
    print("\n".join(summary))
    return int(not ok)


if __name__ == "__main__":
    sys.exit(main())
