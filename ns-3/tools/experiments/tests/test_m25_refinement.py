import importlib.util
from pathlib import Path
import unittest


SPEC = importlib.util.spec_from_file_location(
    'm25_refinement', Path(__file__).resolve().parents[1] / 'm25_refinement.py')
m25 = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m25)


def series():
    return dict(strategy=0, x=[20.5, 21.5, 25.5], y=[100., 300., 900.],
                n=[1, 3, 2], run_n=[1, 1, 1], selected=6)


class M25RefinementTest(unittest.TestCase):
    def test_shared_time_bins_weight_groups_by_source_sample_count(self):
        result = m25.refine_series(series(), 'time_weighted', 5)
        self.assertEqual(result['x'][:2], [22.5, 27.5])
        self.assertEqual(result['y'][:3], [250., 900., None])
        self.assertEqual(result['n'][:3], [4, 2, 0])

    def test_time_bins_preserve_missing_gaps(self):
        s = series(); s['x'] = [20.5, 21.5, 35.5]
        result = m25.refine_series(s, 'time_weighted', 5)
        self.assertEqual(result['y'][:4], [250., None, None, 900.])

    def test_rolling_weighted_mean_uses_partial_edge_windows(self):
        result = m25.refine_series(series(), 'rolling_weighted', 3)
        self.assertEqual(result['y'], [250., 2800 / 6, 540.])
        self.assertEqual(result['n'], [4, 6, 5])

    def test_rolling_median_is_applied_equally_without_deleting_points(self):
        s = series(); s['y'] = [100., 900., 200.]
        result = m25.refine_series(s, 'rolling_median', 3)
        self.assertEqual(result['x'], s['x'])
        self.assertEqual(result['y'], [500., 200., 550.])

    def test_centering_removes_each_curve_sample_weighted_mean(self):
        result = m25.refine_series(series(), 'centered', None)
        self.assertAlmostEqual(result['center_ms'], 2800 / 6)
        self.assertAlmostEqual(sum(v * n for v, n in zip(result['y'], result['n'])), 0)

    def test_source_is_never_mutated(self):
        s = series(); before = repr(s)
        m25.refine_series(s, 'rolling_weighted', 3)
        self.assertEqual(repr(s), before)

    def test_unknown_operation_is_rejected(self):
        with self.assertRaises(ValueError):
            m25.refine_series(series(), 'unknown', 3)

    def test_window_must_be_odd(self):
        with self.assertRaises(ValueError):
            m25.refine_series(series(), 'rolling_median', 2)


if __name__ == '__main__':
    unittest.main()
