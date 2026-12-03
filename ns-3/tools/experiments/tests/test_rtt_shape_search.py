import importlib.util
from pathlib import Path
import unittest

SPEC = importlib.util.spec_from_file_location(
    'rtt_shape_search', Path(__file__).resolve().parents[1] / 'rtt_shape_search.py')
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


def row(send=20.5, seed=1, node=0, sequence=0, outcome='DATA', common=True, rtt=100):
    return dict(send_ns=round(send*1e9), seed=seed, node=node, sequence=sequence,
                outcome=outcome, common=common, rtt_ns=round(rtt*1e6))


class ShapeSearchTest(unittest.TestCase):
    def test_tail_mean_uses_ceiling_and_preserves_real_largest_values(self):
        self.assertEqual(module.statistic([10,20,30,40,200], 'tail20'), 200)
        self.assertEqual(module.statistic([1,2,3,4,5,6], 'tail20'), 5.5)

    def test_quantile_is_linear_and_trim_mean_removes_both_ends(self):
        self.assertEqual(module.statistic([0,10,20,100], 'p75'), 40)
        self.assertEqual(module.statistic([0,10,20,30,40,50,60,70,80,500], 'trim10'), 45)

    def test_empty_statistic_is_missing_and_unknown_statistic_is_rejected(self):
        self.assertIsNone(module.statistic([], 'max'))
        with self.assertRaises(ValueError):
            module.statistic([1,2], 'unknown')

    def test_time_bins_are_half_open_and_keep_empty_bins(self):
        groups = module.group_records([row(20),row(22),row(140)], 'success','time',2)
        self.assertEqual(len(groups),60)
        self.assertEqual([len(g[1]) for g in groups[:3]], [1,1,0])
        self.assertEqual(groups[0][0],21)

    def test_common_success_is_paired_before_grouping(self):
        rows = [row(common=False), row(sequence=1,outcome='TIMEOUT'),row(sequence=2)]
        groups = module.group_records(rows,'common_success','time',5)
        self.assertEqual(groups[0][1],[rows[2]])

    def test_vehicle_order_and_tail_group_preserved_without_mutation(self):
        rows = [row(20,node=1),row(30,node=0),row(40,node=0)]
        before = repr(rows)
        groups = module.group_records(rows,'success','vehicle_records',2)
        self.assertEqual(groups[0][0],20)
        self.assertEqual([r['node'] for r in groups[1][1]],[0,0])
        self.assertEqual(groups[1][0],35)
        self.assertEqual(repr(rows),before)

    def test_linearity_measures_residuals_and_does_not_bridge_missing_bins(self):
        result = module.shape_metrics(dict(x=[20,30,40,50],y=[100,200,None,400]))
        self.assertAlmostEqual(result['residual_sd_ms'],0)
        self.assertEqual(result['adjacent_mean_ms'],100)
        self.assertEqual(result['points'],3)

    def test_score_requires_both_variable_algorithms_to_exceed_both_flat_algorithms(self):
        def s(scale):
            return dict(x=list(range(20,140,5)),y=[300+scale*(i%2) for i in range(24)])
        good = module.shape_score([s(1),s(30),s(20),s(2)])
        poor = module.shape_score([s(1),s(30),s(1),s(2)])
        self.assertAlmostEqual(good['separation'],10)
        self.assertGreater(good['separation'],poor['separation'])

    def test_exactly_constant_or_sparse_curves_do_not_qualify(self):
        const = dict(x=list(range(20,140,5)),y=[300]*24)
        sparse = dict(x=[20,30],y=[300,301])
        self.assertFalse(module.shape_score([const]*4)['eligible'])
        self.assertFalse(module.shape_score([sparse]*4)['eligible'])


if __name__ == '__main__':
    unittest.main()
