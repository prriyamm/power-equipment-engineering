"""Classify changes in the PR merge tree for independent engineering and software review."""
import subprocess
import sys
from pathlib import Path


def review(base):
    changes = subprocess.check_output(
        ["git", "diff", "--no-renames", "--name-only", "-z", base, "HEAD"], text=True
    ).strip("\0").split("\0")
    groups = {
        "Engineering logic and units": ("calculations/pecalc/",),
        "Data status and standards": ("calculations/pecalc/data/",),
        "Reference expectations and assumptions": ("validation/", "examples/"),
        "UI state, persistence, drawings and exports": ("app/",),
        "Build permissions and agent policy": (".github/", "tools/", "AGENTS.md", "CLAUDE.md"),
    }
    print("## Review scope")
    for label, prefixes in groups.items():
        count = sum(name.startswith(prefixes) for name in changes)
        if count:
            print(f"- {label} · {count} changed paths")
    if any(name.startswith(("calculations/pecalc/", "validation/", "examples/")) for name in changes):
        print("**Human engineering review required.** Inspect sources, bounds, units and reference changes.")
        if not any(name.startswith(("calculations/tests/", "validation/")) for name in changes):
            print("::warning::Calculation changes without updated engine tests or reference cases.")
    if any(name.startswith(("private/", "CLAUDE.local.md", ".env", ".venv/")) for name in changes):
        raise SystemExit("Local-only paths detected")
    for name in ("AGENTS.md", ".github/copilot-instructions.md", "CLAUDE.md", "GEMINI.md"):
        if not Path(name).is_file() or (name != "AGENTS.md" and "AGENTS.md" not in Path(name).read_text()):
            raise SystemExit(f"Missing guidance or AGENTS.md reference in {name}")


if __name__ == "__main__":
    review(sys.argv[1])
