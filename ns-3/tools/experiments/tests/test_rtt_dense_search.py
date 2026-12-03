import importlib.util
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(HERE))
SPEC = importlib.util.spec_from_file_location('rtt_dense_search',HERE/'rtt_dense_search.py')
dense = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(dense)


def row(time, rtt=100, seed=1):
    return dict(send_ns=round(time*1e9),rtt_ns=round(rtt*1e6),seed=seed)


class DenseRttTest(unittest.TestCase):
    def test_window_centers_are_dense_and_boundaries_are_half_open(self):
        records=[row(20),row(20.5),row(22.5),row(140)]
        windows=dense.time_windows(records,4,1)
        self.assertEqual(len(windows),120)
        self.assertEqual(windows[0]['x'],20.5)
        self.assertEqual(windows[-1]['x'],139.5)
        self.assertEqual(windows[0]['records'],records[:2])
        self.assertEqual(windows[1]['records'],records[:3])
        self.assertEqual(windows[0]['left_s'],20)
        self.assertEqual(windows[0]['right_s'],22.5)

    def test_window_overlap_reuses_requests_without_creating_unique_samples(self):
        record=row(80,777)
        series=dense.dense_series(dense.time_windows([record],8,1),'max',0)
        self.assertEqual(series['selected'],1)
        self.assertEqual(sum(series['n']),8)
        self.assertEqual(sum(v is not None for v in series['y']),8)
        self.assertTrue(all(v in (777,None) for v in series['y']))

    def test_empty_windows_stay_missing_and_partial_edges_use_available_records(self):
        records=[row(20.2,200),row(139.8,900,2)]
        series=dense.dense_series(dense.time_windows(records,4,1),'mean',1)
        self.assertEqual(series['y'][0],200)
        self.assertIsNone(series['y'][50])
        self.assertEqual(series['y'][-1],900)
        self.assertEqual(series['n'][50],0)
        self.assertEqual(series['run_n'][-1],1)

    def test_source_order_and_values_never_mutated(self):
        rows=[row(24,800),row(20,100)];before=repr(rows)
        dense.time_windows(rows,6,1)
        self.assertEqual(repr(rows),before)

    def test_invalid_parameters_are_rejected(self):
        for width,stride in [(0,1),(5,0),(5,.7)]:
            with self.assertRaises(ValueError):dense.time_windows([],width,stride)

    def test_point_density_rejects_sparse_but_accepts_reference_scale(self):
        def series(count,amplitude):
            return dict(x=[20+120*(i+.5)/count for i in range(count)],
                        y=[300+amplitude*(i%2) for i in range(count)])
        sparse=dense.density_score([series(15,a) for a in (1,50,30,2)])
        dense_result=dense.density_score([series(100,a) for a in (1,50,30,2)])
        self.assertFalse(sparse['dense_eligible'])
        self.assertTrue(dense_result['dense_eligible'])


if __name__=='__main__':
    unittest.main()
