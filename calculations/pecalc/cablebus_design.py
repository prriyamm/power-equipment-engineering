"""Cable bus designer: generate, check and rank complete design options.

For a required voltage and current, every practical combination of conductor
size, conductors per phase and stacked tiers that CSA C22.2 No. 273 Figure 3
has an arrangement for (1 to 10 per phase, 1 to 3 tiers) is laid out with the
code spacing (one cable diameter clear between cables and between tiers,
NEC 370 / CSA C22.2 No. 273 free-air basis), fitted into the smallest standard
enclosure, and run through the full cable bus analysis (best Figure 3 pattern,
current sharing, ampacity, enclosure induced current, voltage drop). The best
options are then checked for short-circuit forces on the support blocks.

Enclosure sizes and clearances are catalogue/design inputs, not code values.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field, replace

from . import conductors as cond
from . import tradeoffs, validate
from .cablebus import (CableBusInput, analyse, construction, default_terminal_temp_c, figure3_patterns,
                       pattern_positions, per_cable_ampacity, require_ambient_below, resolve_method,
                       termination_ampacity)
from .thermal import free_air_ampacity

# Typical support-block laminate properties (MPa). [UNVERIFIED: typical NEMA LI 1 / supplier
# datasheet values; use the block supplier's tested rating when available]
BLOCK_MATERIALS = {
    "GPO-3": {"tensile": 69.0, "flexural": 165.0, "compressive": 240.0},
    "GPO-2": {"tensile": 69.0, "flexural": 150.0, "compressive": 240.0},
    "GPO-1": {"tensile": 55.0, "flexural": 125.0, "compressive": 205.0},
}
INCH = 25.4


@dataclass
class DesignRequest:
    code: str = "NEC"
    voltage_v: float = 600.0
    current_a: float = 2000.0
    power_factor: float = 0.9
    frequency_hz: float = 60.0
    length_m: float = 60.0
    ambient_c: float = 40.0
    material: str = "Cu"
    sizes: tuple[str, ...] | None = None          # default: 500-1000 kcmil
    max_per_phase: int = 12
    extra_per_phase: int = 2                       # also try this many more than the minimum
    tier_options: tuple[int, ...] = (1, 2, 3, 4)
    ampacity_method: str = "auto"
    insulation_temp_c: int = 90
    terminal_temp_c: int | None = None             # None: 75 C up to 2000 V, 90 C above (see CableBusInput)
    # MV cable construction (needed above 2000 V; same for every size of a voltage class)
    insulation: str = "XLPE"
    insulation_mm: float | None = None
    shield_mm: float = 0.0
    jacket_mm: float = 0.0
    jacket: str = "PVC"
    shield_bonding: str | None = None              # default: single_point above 2000 V, none below
    # Enclosure catalogue (inside dimensions, inches) and clearances
    enclosure_widths_in: tuple[float, ...] = (12, 18, 24, 30, 36, 42, 48)
    enclosure_heights_in: tuple[float, ...] = (6, 8, 10, 12, 14, 16)
    edge_clearance_mm: float = 25.0                # outer cable to side rail (block end) [design default]
    vertical_clearance_mm: float = 25.0            # block to cover / bottom [design default]
    block_lip_mm: float = 10.0                     # block material above/below the cable
    enclosure_alloy: str = "6063-T6"
    side_thickness_mm: float = 6.35
    covers_continuous: bool = False
    # Short circuit and support blocks
    fault_ka: float | None = None
    fault_clearing_s: float | None = None          # enables the conductor short-circuit withstand check
    shield_voltage_limit_v: float | None = None    # owner / utility limit on the single-point standing voltage
    x_over_r: float = 15.0
    support_span_m: float = 0.9144
    block_material: str = "GPO-3"
    block_thickness_mm: float = 25.4               # block thickness along the run
    block_safety_factor: float = 2.0
    block_rated_load_n: float | None = None        # tested load per cable position, if known
    max_loading_pct: float = 95.0                  # design margin on the most loaded cable
    max_vd_pct: float = 3.0
    top_n: int = 8
    allow_placeholder_data: bool = False
    pareto: bool = False
    conductor_per_litre: float | None = None
    enclosure_per_m2: float | None = None
    assembly_per_m: float | None = None
    energy_per_kwh: float | None = None
    equivalent_hours: float = 8760.0


@dataclass
class DesignOption:
    rank: int
    size: str
    per_phase: int
    tiers: int
    pattern: str
    enclosure_in: str
    inside_w_mm: float
    inside_h_mm: float
    cable_od_mm: float
    max_loading_pct: float
    vd_pct: float
    loss_kw: float
    enclosure_loss_kw: float
    copper_mm2_per_phase: float
    passed: bool
    failed_checks: list[str]
    block_load_n: float | None = None
    block_stress_mpa: float | None = None
    block_allowable_mpa: float | None = None
    tags: list[str] = field(default_factory=list)
    case_inputs: dict = field(default_factory=dict)
    bom: dict = field(default_factory=dict)
    annual_kwh: float = 0.0
    build_cost: float | None = None
    cost_25y: float | None = None

    @property
    def label(self) -> str:
        return (f"{self.per_phase} x {cond.size_label(self.size)} per phase, {self.tiers} tier(s), "
                f"{self.enclosure_in} enclosure")


@dataclass
class DesignResult:
    request: DesignRequest
    options: list[DesignOption]
    considered: int
    notes: list[str]

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2, default=str)


def _base_input(req: DesignRequest, size: str) -> CableBusInput:
    bonding = req.shield_bonding or ("single_point" if req.voltage_v > 2000 else "none")
    return CableBusInput(
        code=req.code, voltage_v=req.voltage_v, current_a=req.current_a, power_factor=req.power_factor,
        frequency_hz=req.frequency_hz, length_m=req.length_m, material=req.material, size=size,
        insulation_temp_c=req.insulation_temp_c, terminal_temp_c=req.terminal_temp_c, ambient_c=req.ambient_c,
        ampacity_method=req.ampacity_method, insulation=req.insulation, insulation_mm=req.insulation_mm,
        shield_mm=req.shield_mm, jacket_mm=req.jacket_mm, jacket=req.jacket, shield_bonding=bonding,
        max_vd_pct=req.max_vd_pct, fault_clearing_s=req.fault_clearing_s,
        shield_voltage_limit_v=req.shield_voltage_limit_v, enclosure_alloy=req.enclosure_alloy, side_thickness_mm=req.side_thickness_mm,
        covers_continuous=req.covers_continuous, x_over_r=req.x_over_r, support_span_m=req.support_span_m,
        allow_placeholder_data=req.allow_placeholder_data, field_distances_m=(1.0,))


def _cable_od(req: DesignRequest, base: CableBusInput) -> float:
    cons = construction(base)
    if cons:
        return cons.de_mm
    if req.voltage_v > 2000:
        raise ValueError("Above 2000 V give the cable construction (insulation_mm, shield_mm, jacket_mm)")
    return cond.cable_od_mm(base.size)


def _estimate_ampacity(base: CableBusInput, od: float) -> float:
    """Per-cable ampacity ignoring sharing imbalance and shield loss (screening only)."""
    if resolve_method(base) == "calculated":
        cons = construction(base)
        if cons is None:
            raise ValueError("Calculated ampacity needs the cable construction")
        require_ambient_below(base.ambient_c, base.insulation_temp_c)
        return free_air_ampacity(cons, base.ambient_c, "isolated", 0.0, base.frequency_hz, 2 * od).ampacity_a
    return per_cable_ampacity(base)[0]


def _fit_enclosure(req: DesignRequest, span: float, tiers: int, od: float) -> tuple[float, float] | None:
    """Smallest catalogue enclosure for a layout `span` pitches wide (outer cable centres) and `tiers` high."""
    pitch = 2 * od
    need_w = span * pitch + od + 2 * req.edge_clearance_mm
    need_h = (tiers - 1) * pitch + od + 2 * req.block_lip_mm + 2 * req.vertical_clearance_mm
    best = None
    for w in req.enclosure_widths_in:
        for h in req.enclosure_heights_in:
            if w * INCH >= need_w and h * INCH >= need_h and (best is None or w * h < best[0] * best[1]):
                best = (w, h)
    return best


def _validate_request(req: DesignRequest) -> None:
    validate.voltage("voltage_v", req.voltage_v)
    validate.positive("current_a", req.current_a, "A")
    validate.positive("length_m", req.length_m, "m")
    validate.positive("frequency_hz", req.frequency_hz, "Hz")
    validate.count_at_least("max_per_phase", req.max_per_phase)
    if not req.tier_options:
        raise ValueError("tier_options must list at least one tier count")
    for t in req.tier_options:
        validate.count_at_least("tiers (tier_options)", t)
    if req.fault_ka is not None:
        validate.non_negative("fault_ka", req.fault_ka, "kA")
    if req.fault_clearing_s is not None:
        validate.clearing_time("fault_clearing_s", req.fault_clearing_s)
    if req.shield_voltage_limit_v is not None:
        validate.positive("shield_voltage_limit_v", req.shield_voltage_limit_v, "V")


def design_options(req: DesignRequest) -> DesignResult:
    _validate_request(req)
    tradeoffs.validate_prices(req)
    sizes = [cond.normalize_size(s) for s in (req.sizes or ("500", "600", "750", "1000"))]
    notes: list[str] = []
    if 600 < req.voltage_v <= 2000 and not req.insulation_mm:
        notes.append("Cable OD is estimated from a 600 V insulation wall, but voltage_v is "
                     f"{req.voltage_v:g} V: give insulation_mm (cable construction) for the real cable.")
    candidates = []
    considered = 0
    for size in sizes:
        base = _base_input(req, size)
        od = _cable_od(req, base)
        a_est = _estimate_ampacity(base, od)
        # Termination limit (NEC 110.14(C), Table 310.16) also caps the load per conductor.
        a_term = termination_ampacity(base, size, base.terminal_temp_c or default_terminal_temp_c(base.voltage_v)[0])[0]
        if a_term is not None:
            a_est = min(a_est, a_term)
        n_min = max(1, math.ceil(req.current_a / a_est))
        if n_min > req.max_per_phase:
            notes.append(f"{cond.size_label(size)}: needs {n_min} per phase (> {req.max_per_phase}); skipped.")
            continue
        if not figure3_patterns(n_min):
            notes.append(f"{cond.size_label(size)}: needs {n_min} per phase; CSA 273 Figure 3 covers 1 to 10; "
                         "skipped.")
            continue
        for n in range(n_min, min(req.max_per_phase, n_min + req.extra_per_phase) + 1):
            for tiers in req.tier_options:
                pats = figure3_patterns(n, tiers)
                if not pats:
                    continue
                # Widest Figure 3 arrangement with this tier count, in pitches (analyse picks among them).
                span = max(max(x for x, *_ in pattern_positions(p)) for p in pats)
                fit = _fit_enclosure(req, span, tiers, od)
                if fit is None:
                    continue
                considered += 1
                inp = replace(base, conductors_per_phase=n, tiers=tiers, cable_od_mm=od,
                              enclosure_width_mm=fit[0] * INCH,
                              enclosure_height_mm=fit[1] * INCH)
                r = analyse(inp, compare_bonding=False)
                failed = [c["name"] for c in r.checks if not c["passed"]]
                if r.max_loading_pct > req.max_loading_pct:
                    failed.append(f"Loading above {req.max_loading_pct:g} %")
                candidates.append(DesignOption(
                    0, size, n, tiers, r.pattern, f'{fit[0]:g} x {fit[1]:g} in', round(fit[0] * INCH, 1),
                    round(fit[1] * INCH, 1), round(od, 1), r.max_loading_pct, r.vd_pct,
                    round((r.conductor_loss_w + r.shield_loss_w + r.enclosure_loss_w) / 1000, 2),
                    round(r.enclosure_loss_w / 1000, 2), round(cond.area_mm2(size) * n, 0), not failed, failed,
                    case_inputs=asdict(replace(inp, fault_ka=req.fault_ka))))
                tradeoffs.estimate(req, candidates[-1], cond.area_mm2(size),
                                   r.conductor_loss_w + r.shield_loss_w + r.enclosure_loss_w)

    block_mat = BLOCK_MATERIALS.get(req.block_material)
    block_allow = block_mat["tensile"] / req.block_safety_factor if block_mat else None
    block_done: set[int] = set()

    def block_ok(c: DesignOption) -> bool:
        """Support-block check at fault_ka (once per option); updates c.passed / c.failed_checks."""
        if not req.fault_ka:
            return c.passed
        if id(c) not in block_done:
            block_done.add(id(c))
            inp = CableBusInput(**{**c.case_inputs, "fault_ka": req.fault_ka})
            r = analyse(inp, compare_bonding=False)
            load = r.fault_force_n_per_m * req.support_span_m          # N on one block at the worst cable
            ligament = min(r.pitch_mm - r.cable_od_mm, r.cable_od_mm)
            stress = load / (req.block_thickness_mm * ligament)          # N/mm2 = MPa
            c.block_load_n, c.block_stress_mpa = round(load), round(stress, 1)
            c.block_allowable_mpa = None if block_allow is None else round(block_allow, 1)
            if block_allow is not None and stress > block_allow:
                c.passed = False
                c.failed_checks.append(f"{req.block_material} block web stress {stress:.1f} > {block_allow:.1f} MPa")
            if req.block_rated_load_n and load > req.block_rated_load_n:
                c.passed = False
                c.failed_checks.append(f"Block load {load:.0f} N > rated {req.block_rated_load_n:.0f} N")
            # Conductor withstand at this fault level (the first analysis ran without fault_ka).
            for chk in r.checks:
                if not chk["passed"] and chk["name"] not in c.failed_checks:
                    c.passed = False
                    c.failed_checks.append(chk["name"])
        return c.passed

    # Rank and tag only options that pass every check including the support blocks; the block check runs
    # lazily in rank order, so only as many options as are needed are analysed a second time.
    def best(options: list[DesignOption], key) -> DesignOption | None:
        return next((c for c in sorted(options, key=key) if block_ok(c)), None)

    prelim = [c for c in candidates if c.passed]
    cost_key = lambda c: (c.copper_mm2_per_phase, c.inside_w_mm * c.inside_h_mm, c.max_loading_pct)
    if req.pareto:
        passing = tradeoffs.frontier([c for c in prelim if block_ok(c)])
        notes.append("Pareto comparison covers generated candidates only. Margin uses worst cable loading.")
    else:
        passing = []
        for c in sorted(prelim, key=cost_key):
            if len(passing) >= req.top_n:
                break
            if block_ok(c):
                passing.append(c)
        if prelim:
            least_cu = best(prelim, lambda c: (c.copper_mm2_per_phase, c.inside_w_mm * c.inside_h_mm))
            smallest = best(prelim, lambda c: (c.inside_w_mm * c.inside_h_mm, c.copper_mm2_per_phase))
            margin = best(prelim, lambda c: (c.max_loading_pct, c.copper_mm2_per_phase))
            for c, tag in ((least_cu, "least copper"), (smallest, "smallest enclosure"), (margin, "most margin")):
                if c is None:
                    continue
                c.tags.append(tag)
                if c not in passing:
                    passing.append(c)
    failing = sorted((c for c in candidates if not c.passed), key=lambda c: c.max_loading_pct)
    ranked = passing + (failing[: max(0, req.top_n - len(passing))] if len(passing) < 3 else [])
    if req.pareto:
        ranked = passing or failing[:req.top_n]
    notes.append("Budget estimate only. Three phase cables, rectangular inside perimeter and assembly. "
                 "25 years at constant energy price, no discount, escalation, accessories or waste.")
    for i, c in enumerate(ranked, 1):
        c.rank = i

    if req.fault_ka:
        notes.append(f"Support blocks: {req.block_material}, {req.block_thickness_mm:g} mm thick along the run, "
                     f"supports every {req.support_span_m:g} m. Web stress = peak cable force x span / "
                     f"(block thickness x ligament between cables), allowable = tensile strength / "
                     f"{req.block_safety_factor:g} [screening; material values UNVERIFIED]. A tested block "
                     "rating (CSA C22.2 No. 273 / IEEE C37.23 short-circuit test) governs.")
        if not req.fault_clearing_s:
            notes.append("Conductor short-circuit withstand incomplete: give fault_clearing_s "
                         "(cable bus analysis reports it as a failed check until then).")
    notes.append("Enclosure sizes are a configurable catalogue (inside width x height, inches); clearances "
                 f"{req.edge_clearance_mm:g} mm to the side rails and {req.vertical_clearance_mm:g} mm to the covers "
                 "are design defaults, not code values.")
    notes.append("Spacing basis: one cable diameter clear between cables and between tiers (free-air rating, "
                 "NEC 370 / CSA C22.2 No. 273) [clause text UNVERIFIED].")
    if req.code == "CEC" and req.voltage_v <= 2000 and req.ampacity_method in ("auto", "table"):
        notes.append("CEC low-voltage table method requires the CSA C22.1 tables to be entered first.")
    return DesignResult(req, ranked, considered, notes)
