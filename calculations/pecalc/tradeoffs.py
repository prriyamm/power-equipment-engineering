"""Screening estimates in one user-selected currency. No vendor rates are assumed."""
from . import validate


def validate_prices(req):
    rates = (req.conductor_per_litre, req.enclosure_per_m2, req.assembly_per_m, req.energy_per_kwh)
    if any(v is not None for v in rates):
        if None in rates:
            raise ValueError("Enter all four cost rates or leave them all blank")
        for key, rate in zip(("conductor", "enclosure", "assembly", "energy"), rates):
            validate.non_negative(key, rate, "currency units")
    validate.positive("equivalent_hours", req.equivalent_hours, "hours/year")
    if req.equivalent_hours > 8760:
        raise ValueError("Equivalent full-loss hours must be at most 8760")


def estimate(req, option, area_mm2, loss_w):
    cable = 3 * option.per_phase * req.length_m
    litres = cable * area_mm2 / 1000
    surface = 2 * (option.inside_w_mm + option.inside_h_mm) * req.length_m / 1000
    annual = loss_w / 1000 * req.equivalent_hours
    option.bom = dict(cable_m=round(cable, 3), conductor_l=round(litres, 3),
                      enclosure_m2=round(surface, 3), run_m=req.length_m)
    option.annual_kwh = round(annual, 2)
    if req.conductor_per_litre is not None:
        build = litres * req.conductor_per_litre + surface * req.enclosure_per_m2 + req.length_m * req.assembly_per_m
        option.build_cost = round(build, 2)
        option.cost_25y = round(build + 25 * annual * req.energy_per_kwh, 2)


def frontier(options):
    """Minimize every objective. Keep ties and every non-dominated design."""
    objectives = [
        ("smallest enclosure", lambda c: c.inside_h_mm * c.inside_w_mm),
        ("lowest losses", lambda c: c.annual_kwh),
        ("most margin", lambda c: c.max_loading_pct),
    ]
    if options and options[0].build_cost is not None:
        objectives += [("lowest build", lambda c: c.build_cost), ("lowest 25-year cost", lambda c: c.cost_25y)]
    else:
        objectives.append(("least material", lambda c: c.bom["conductor_l"]))
    scores = [tuple(fn(c) for _, fn in objectives) for c in options]
    minima = tuple(map(min, zip(*scores)))
    kept = []
    for candidate, score in zip(options, scores):
        if any(other != score and all(a <= b for a, b in zip(other, score)) for other in scores):
            continue
        candidate.tags.extend(label for (label, _), x, low in zip(objectives, score, minima) if x == low)
        if not candidate.tags:
            candidate.tags.append("trade-off")
        kept.append(candidate)
    return sorted(kept, key=lambda c: (not c.tags or c.tags == ["trade-off"], c.cost_25y or 0, c.annual_kwh))
