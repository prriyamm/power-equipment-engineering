import unittest
from types import SimpleNamespace

from pecalc.cablebus_design import DesignRequest, design_options
from pecalc.tradeoffs import estimate, frontier
from pecalc.regression import check_result


class Tradeoffs(unittest.TestCase):
    def test_hand_estimate(self):
        req = DesignRequest(length_m=10, conductor_per_litre=2, enclosure_per_m2=3,
                            assembly_per_m=4, energy_per_kwh=.1, equivalent_hours=1000)
        o = SimpleNamespace(per_phase=2, inside_w_mm=300, inside_h_mm=200)
        estimate(req, o, 100, 2000)
        self.assertEqual(o.bom, dict(cable_m=60, conductor_l=6, enclosure_m2=10, run_m=10))
        self.assertEqual((o.build_cost, o.annual_kwh, o.cost_25y), (82, 2000, 5082))

    def test_dominated_and_ties(self):
        def option(area, energy):
            return SimpleNamespace(inside_h_mm=1, inside_w_mm=area, annual_kwh=energy, max_loading_pct=85,
                                   build_cost=None, cost_25y=None, bom={"conductor_l": 5}, tags=[])
        a, b, c, d = option(2, 5), option(4, 2), option(4, 5), option(2, 5)
        self.assertEqual(frontier([a, b, c, d]), [b, a, d])
        self.assertFalse(c.tags)
        self.assertEqual(frontier([]), [])

    def test_missing_time_is_never_a_pass(self):
        for pareto in (False, True):
            r = design_options(DesignRequest(current_a=1000, fault_ka=10, sizes=("500",), pareto=pareto))
            self.assertTrue(r.options)
            self.assertFalse(any(o.passed or o.tags for o in r.options))
            self.assertTrue(any("NOT CHECKED" in str(o.failed_checks) for o in r.options))

    def test_bad_rates(self):
        for values in (dict(energy_per_kwh=.12), dict(equivalent_hours=9000), dict(equivalent_hours=float("nan"))):
            with self.assertRaises(ValueError):
                design_options(DesignRequest(**values))

    def test_regressions_are_detected(self):
        spec = dict(module="bus", passed=True, failures=[], metrics={"rise_c": [10, .1]})
        for result in (SimpleNamespace(passed=False, checks=[]), SimpleNamespace(passed=True, checks=[], rise_c=12)):
            with self.assertRaises(ValueError):
                check_result(result, spec)
