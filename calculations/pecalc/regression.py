"""Check published examples against explicit outcomes, including deliberate failures."""
import json
import math

from .cases import Case
from .report import render


def check_result(result, spec):
    passed = bool(result.recommended) if spec["module"] == "feeder" else result.passed
    failures = sorted(c["name"] for c in getattr(result, "checks", []) if not c["passed"])
    if passed != spec["passed"] or failures != sorted(spec["failures"]):
        raise ValueError(f"expected {spec['passed']}, {spec['failures']}, got {passed}, {failures}")
    for key, (expected, tolerance) in spec["metrics"].items():
        actual = result
        for part in key.split("."):
            actual = actual[part] if isinstance(actual, dict) else getattr(actual, part)
        if not math.isclose(actual, expected, rel_tol=0, abs_tol=tolerance):
            raise ValueError(f"{key} = {actual}, expected {expected} ± {tolerance}")
    return passed


def examples(root):
    specs = json.loads((root / "validation/examples.json").read_text(encoding="utf-8"))
    paths = {p.name: p for p in (root / "examples").glob("*.json")}
    if not specs or paths.keys() != specs.keys():
        raise ValueError(f"Missing examples or expectations: {paths.keys() ^ specs.keys()}")
    for name, spec in specs.items():
        try:
            case = Case.load(paths[name])
            if case.module != spec["module"]:
                raise ValueError("unexpected module")
            result = case.run()
            render(case, result)
            passed = check_result(result, spec)
            yield name, "expected PASS" if passed else "expected FAIL: " + ", ".join(spec["failures"]), True
        except Exception as exc:
            yield name, str(exc), False
