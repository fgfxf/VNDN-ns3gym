"""Behavioral checks for the exploratory RTT gallery, independent of real runs."""
import importlib.util
from pathlib import Path
import unittest


SPEC = importlib.util.spec_from_file_location(
    'rtt_gallery', Path(__file__).resolve().parents[1] / 'rtt_gallery.py')
gallery = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gallery)


def record(time, delay, outcome='DATA', seed=1, node=1, common=True, near=False):
    return dict(send_ns=round(time * 1e9), rtt_ns=round(delay * 1e6),
                outcome=outcome, seed=seed, node=node, sequence=round(time * 100),
                common=common, near_handover=near)


def method(**changes):
    result = dict(cohort='success', grouping='time', width=5, statistic='mean',
                  weighting='requests')
    result.update(changes)
    return result


class RttGalleryTest(unittest.TestCase):
    def test_success_filter_uses_terminal_flag_before_grouping(self):
        result = gallery.aggregate([record(20, 100), record(21, 3000, 'TIMEOUT')], method())
        self.assertEqual(result['y'][0], 100)
        self.assertEqual(result['n'][0], 1)

    def test_all_requests_includes_actual_timeout_wait(self):
        result = gallery.aggregate([record(20, 100), record(21, 3000, 'TIMEOUT')],
                                   method(cohort='all'))
        self.assertEqual(result['y'][0], 1550)

    def test_half_open_bins_and_empty_bins_remain_missing(self):
        result = gallery.aggregate([record(20, 100), record(25, 200), record(140, 999)], method())
        self.assertEqual(result['y'][:3], [100, 200, None])
        self.assertEqual(sum(result['n']), 2)
        self.assertEqual(result['x'][0], 22.5)

    def test_quantile_is_linear_interpolation(self):
        result = gallery.aggregate([record(20, 100), record(21, 300)],
                                   method(statistic='p95'))
        self.assertEqual(result['y'][0], 290)

    def test_block_tail_is_retained_and_uses_mean_send_time(self):
        result = gallery.aggregate([record(20, 100), record(21, 300), record(22, 900)],
                                   method(grouping='records', width=2))
        self.assertEqual(result['x'], [20.5, 22])
        self.assertEqual(result['y'], [200, 900])
        self.assertEqual(result['n'], [2, 1])

    def test_pooled_mean_and_equal_run_mean_have_distinct_weights(self):
        records = [record(20, 100, seed=1), record(21, 100, seed=1), record(20, 400, seed=2)]
        self.assertEqual(gallery.aggregate(records, method())['y'][0], 200)
        self.assertEqual(gallery.aggregate(records, method(weighting='runs'))['y'][0], 250)

    def test_common_success_is_paired_and_excludes_other_successes(self):
        records = [record(20, 100, common=True), record(21, 999, common=False)]
        result = gallery.aggregate(records, method(cohort='common_success'))
        self.assertEqual(result['y'][0], 100)
        self.assertEqual(result['selected'], 1)

    def test_handover_filter_uses_reference_mask(self):
        records = [record(20, 100, near=True), record(21, 999, near=False)]
        result = gallery.aggregate(records, method(cohort='handover_success'))
        self.assertEqual(result['y'][0], 100)

    def test_vehicle_concatenation_precedes_aggregation(self):
        records = [record(20, 100, node=1), record(22, 300, node=1),
                   record(21, 900, node=2), record(23, 1100, node=2)]
        chronological = gallery.aggregate(records, method(grouping='records', width=2))
        concatenated = gallery.aggregate(records, method(grouping='vehicle_records', width=2))
        self.assertEqual(chronological['y'], [500, 700])
        self.assertEqual(concatenated['y'], [200, 1000])

    def test_std_is_population_dispersion_and_constant_values_have_zero(self):
        self.assertEqual(gallery.aggregate([record(20, 100), record(21, 300)],
                                          method(statistic='std'))['y'][0], 100)

    def test_unknown_method_is_rejected(self):
        with self.assertRaises(ValueError):
            gallery.aggregate([record(20, 100)], method(cohort='unknown'))


if __name__ == '__main__':
    unittest.main()
