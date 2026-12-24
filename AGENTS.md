# Power Equipment Studio | shared project instructions

Apply these rules to every contributor and automated agent. Start with ARCHITECTURE.md and read only the relevant documents in docs/. Use the latest origin/main as the base for new work. Isolate each task on its own branch and worktree. Preserve existing changes and keep unrelated work out of the PR.

- Define the engineering outcome and an observable acceptance test. Reproduce defects before fixing them. Use deterministic calculations and state assumptions, units, scope, source, edition and clause. Preserve input hashes, engine versions, data fingerprints and uncertainty warnings.
- Read docs/ENGINEERING_PRINCIPLES.md before modifying calculations. Never infer a standard, copy restricted tables, manufacture a reference result or mark an unchecked mandatory check as passing. Keep unverified and placeholder data visible. Never change a baseline just to turn CI green.
- Read docs/DESIGN.md for UI changes. Test the real save, reopen and export workflow and verify saved content. Read docs/THREAT_MODEL.md before changing CI or handling files. Keep customer cases, prices, internal context and personal paths out of this public repository.
- Use python -m pip install -r app/test-requirements.txt in an isolated environment. Run python tools/verify.py --all before submitting. Report exact failures or omitted checks. Attach evidence and describe uncertainty in the PR. For development shortcuts see docs/VALIDATION.md.
- Submit focused PRs. Require human engineering review before merging changes to formulas, standards, safety checks, reference expectations and data. Never self-certify, auto-approve or auto-merge such changes. Only publish when authorized.
