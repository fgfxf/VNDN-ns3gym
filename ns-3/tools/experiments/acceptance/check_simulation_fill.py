"""Acceptance checks for the 14 self-contained teacher-requested figures.

Run this explicit artifact acceptance entry from ns-3 with the preserved
2026-10-26 source tables available:
    python3.8 tools/experiments/acceptance/check_simulation_fill.py -v
It deliberately lives outside default unittest discovery: historical evidence
is a prerequisite for this task acceptance, not for a fresh source checkout.
This suite reads sealed evidence but never runs simulation, training or waf.
"""
import ast
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import statistics
import struct
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.text import Text


ROOT = Path(__file__).resolve().parents[3]
PACKAGE = ROOT / 'docs/ai/仿真图填充'
SOURCE = ROOT / 'data/experiments/paper-figures-followup-20261026/figures-paper-20261026'
SCENES = ('circle', 'grid', 'spidermap')
SCENE_ZH = ('圆圈', '方阵', '蜘蛛网')
METRICS = ('extra_data_app_attempts', 'mean_success_rtt_ms', 'isr_percent', 'network_mbit')
PRIMARY = [(f'{6 + offset * 3 + index:02d}_{label}_{chinese}', scene, scan)
           for offset, (label, scan) in enumerate((('车速', 'speed'),
                                                   ('消费者数量', 'vehicles'),
                                                   ('请求速率', 'interest')))
           for index, (scene, chinese) in enumerate(zip(SCENES, SCENE_ZH))]
SUPPLEMENTS = ('01_信标周期预测准确率', '02_状态表规模', '03_注册与更新报文大小',
               '04_TKAN推理时延', '05_三场景RTT时间变化')
NAMES = SUPPLEMENTS + tuple(item[0] for item in PRIMARY)


def csv_rows(filename):
    with (SOURCE / filename).open(encoding='utf-8', newline='') as stream:
        return list(csv.DictReader(stream))


def literal(path, name):
    for node in ast.parse(path.read_text(encoding='utf-8')).body:
        if isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == name for target in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError('Missing literal {} in {}'.format(name, path.name))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class SimulationFillAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.aggregate = json.loads((SOURCE / 'source-tables/aggregate.json').read_text(encoding='utf-8'))
        cls.conditions = {row['id']: row for row in cls.aggregate['conditions']}
        cls.points = {(row['scene'], row['condition_id'], int(row['strategy']), row['metric']): row
                      for row in cls.aggregate['points']}

    def assertMeanSd(self, actual, samples, repetitions):
        self.assertEqual(len(samples), repetitions)
        self.assertAlmostEqual(actual['estimate'], statistics.mean(samples), places=10)
        self.assertAlmostEqual(actual['run_sd'], statistics.stdev(samples), places=10)
        self.assertEqual(actual['repetitions'], repetitions)

    def test_fourteen_preserved_scripts_and_eleven_active_markdown_png_references(self):
        self.assertEqual({path.stem for path in PACKAGE.glob('*.py')}, set(NAMES))
        markdown = (PACKAGE / '仿真图.md').read_text(encoding='utf-8')
        references = re.findall(r'!\[[^\]]*\]\(([^)]+)\)', markdown)
        self.assertEqual(len(references), 11)
        active = set(NAMES) - set(SUPPLEMENTS[1:4])
        self.assertEqual({Path(name).name for name in references}, {name + '.png' for name in active})
        for reference in references:
            self.assertNotIn('://', reference)
            self.assertTrue((PACKAGE / reference).is_file(), reference)
        for extension in ('png', 'svg', 'pdf'):
            self.assertEqual({path.stem for path in PACKAGE.glob('*.' + extension)}, set(NAMES))

    def test_scripts_have_static_embedded_data_and_side_effect_free_imports(self):
        before_files = {str(path.relative_to(PACKAGE)): digest(path)
                        for path in PACKAGE.rglob('*') if path.is_file()}
        for name in NAMES:
            with self.subTest(figure=name):
                path = PACKAGE / (name + '.py')
                self.assertIsInstance(literal(path, 'DATA'), dict)
                before_figures = set(plt.get_fignums())
                namespace = runpy.run_path(str(path))
                self.assertEqual(namespace['FIGURE_ID'], name)
                self.assertTrue(callable(namespace['draw']))
                self.assertEqual(set(plt.get_fignums()), before_figures)
        after_files = {str(path.relative_to(PACKAGE)): digest(path)
                       for path in PACKAGE.rglob('*') if path.is_file()}
        self.assertEqual(after_files, before_files)

    def test_requested_tick_text_and_axis_titles_preserve_numeric_inputs(self):
        for name, scene, scan in PRIMARY:
            namespace = runpy.run_path(str(PACKAGE / (name + '.py')))
            data = namespace['DATA']
            figure = namespace['draw']()
            try:
                expected = (['10–20', '25–35', '40–55', '55–65'] if scan == 'speed' else
                            ['12', '25', '50', '75', '100'] if scan == 'interest' else
                            ['5', '10', '15', '20'])
                for axis in figure.axes:
                    self.assertEqual([t.get_text() for t in axis.get_xticklabels()], expected)
                    self.assertTrue(axis.get_xlabel().startswith(data['xlabel'] + '\n'))
                self.assertEqual(figure.axes[0].get_ylabel(), 'Number of secondary forwarding')
                self.assertEqual(figure.axes[3].get_ylabel(), 'Network overhead (Mbit)')
            finally:
                plt.close(figure)

    def test_cost_sections_use_numeric_tables_from_saved_measurements(self):
        markdown = (PACKAGE / '仿真图.md').read_text(encoding='utf-8')
        section = markdown.split('## 2、', 1)[1].split('## 3、', 1)[0]
        self.assertNotIn('![', section)
        self.assertIn('| 车辆→缓存内容集合 | 700 |', section)
        self.assertIn('| 缓存内容→持有车辆集合 | 200 |', section)
        payload = literal(PACKAGE / '03_注册与更新报文大小.py', 'DATA')['panels'][0]
        for series in payload['series']:
            label = 'registration' if series['field'] == 'registration' else 'update'
            row = '| ' + label + ' | ' + ' | '.join(
                format(point['estimate'], '.2f') for point in series['points']) + ' |'
            self.assertIn(row, section)
        inference = literal(PACKAGE / '04_TKAN推理时延.py', 'DATA')['panels'][0]
        for index, scene in enumerate(('圆圈', '方阵', '蜘蛛网')):
            values = [series['points'][index]['estimate'] / 1000 for series in inference['series']]
            self.assertIn('| ' + scene + ' | ' + ' | '.join(format(x, '.3f') for x in values) + ' |', section)

    def test_nine_primary_figures_preserve_sealed_data_with_explicit_grid_isr_adoption(self):
        checked_points = 0
        adopted_points = 0
        for name, scene, scan in PRIMARY:
            with self.subTest(figure=name):
                data = literal(PACKAGE / (name + '.py'), 'DATA')
                self.assertEqual(data['scene'], scene)
                self.assertEqual(data['source_scan'], scan)
                self.assertEqual([panel['metric'] for panel in data['panels']], list(METRICS))
                field = {'interest': 'requests', 'speed': 'speed_kmh', 'vehicles': 'vehicles'}[scan]
                conditions = self.aggregate['scans'][scan]
                original_x = [self.conditions[condition][field] for condition in conditions]
                self.assertEqual(data['source_xlabels'], original_x)
                expected_x = [value / 120 for value in original_x] if scan == 'interest' else original_x
                self.assertEqual(data['xlabels'], expected_x)
                for panel in data['panels']:
                    self.assertEqual([int(series['strategy']) for series in panel['series']], [0, 1, 2, 3])
                    for series in panel['series']:
                        self.assertEqual(len(series['points']), len(conditions))
                        for index, (condition, point) in enumerate(zip(conditions, series['points'])):
                            source = self.points[scene, condition, int(series['strategy']), panel['metric']]
                            if (scene == 'grid' and scan in ('vehicles', 'interest')
                                    and panel['metric'] == 'isr_percent' and series['strategy'] == 3):
                                # The new test verifies the adopted 80 ms values independently.
                                # Keep checking every sealed 20 ms value in the reference line.
                                point = panel['original_tkan'][index]
                                adopted_points += 1
                            self.assertEqual(point, {key: source[key] for key in ('estimate', 'run_sd')})
                            checked_points += 1
        self.assertEqual(checked_points, 624)
        self.assertEqual(adopted_points, 9)

    def test_primary_draw_has_four_panels_and_preserves_bar_heights_error_bars(self):
        for name, scene, scan in PRIMARY:
            with self.subTest(figure=name):
                namespace = runpy.run_path(str(PACKAGE / (name + '.py')))
                figure = namespace['draw']()
                try:
                    axes = [axis for axis in figure.axes if axis.axison]
                    self.assertEqual(len(axes), 4)
                    for axis, panel in zip(axes, namespace['DATA']['panels']):
                        points = [point for series in panel['series'] for point in series['points']]
                        expected_heights = [point['estimate'] for point in points if point['estimate'] is not None]
                        self.assertEqual([patch.get_height() for patch in axis.patches], expected_heights)
                        expected_intervals = [(point['estimate'] - point['run_sd'],
                                               point['estimate'] + point['run_sd'])
                                              for point in points if point['estimate'] is not None
                                              and point['run_sd'] is not None]
                        actual_intervals = [(float(segment[0][1]), float(segment[1][1]))
                                            for collection in axis.collections
                                            if hasattr(collection, 'get_segments')
                                            for segment in collection.get_segments() if len(segment) == 2]
                        self.assertEqual(actual_intervals, expected_intervals)
                        low, high = axis.get_ylim()
                        for lower, upper in expected_intervals:
                            self.assertLessEqual(low, lower)
                            self.assertGreaterEqual(high, upper)
                        self.assertEqual(len(axis.get_xticklabels()), len(namespace['DATA']['xlabels']))
                    for text in figure.findobj(match=Text):
                        self.assertIsNone(re.search(r'[\u3400-\u9fff]', text.get_text()), text.get_text())
                finally:
                    plt.close(figure)

    def test_grid_isr_uses_hello80_results_and_retains_original_hello20_line(self):
        source = ROOT / 'docs/ai/方阵兴趣满足率探索_20261203'
        records = literal(source / '作图.py', 'DATA')
        with (source / '逐轮结果.csv').open(encoding='utf-8', newline='') as stream:
            rows = list(csv.DictReader(stream))
        for name, record in zip(('10_消费者数量_方阵', '13_请求速率_方阵'), records):
            with self.subTest(figure=name):
                namespace = runpy.run_path(str(PACKAGE / (name + '.py')))
                panel = namespace['DATA']['panels'][2]
                # All four algorithms must match the selected exploration, including SD.
                self.assertEqual(panel['series'], record['series'])
                self.assertEqual(panel['original_tkan'], record['original_tkan'])
                for condition, point in zip(record['conditions'], panel['series'][3]['points']):
                    samples = [row for row in rows if row['condition'] == condition
                               and int(row['period_ms']) == 80]
                    self.assertEqual(sorted(int(row['seed']) for row in samples), [23009, 23010])
                    values = [100 * int(row['satisfied']) / int(row['generated']) for row in samples]
                    self.assertAlmostEqual(point['estimate'], statistics.mean(values), places=10)
                    self.assertAlmostEqual(point['run_sd'], statistics.stdev(values), places=10)
                figure = namespace['draw']()
                try:
                    self.assertEqual(len(figure.axes), 4)
                    axis = figure.axes[2]
                    lines = [line for line in axis.lines
                             if line.get_label() == 'TKAN-PDF original (20 ms)']
                    self.assertEqual(len(lines), 1)
                    line = lines[0]
                    self.assertEqual(line.get_linestyle(), '--')
                    self.assertEqual(line.get_marker(), 'o')
                    self.assertEqual(list(line.get_xdata()),
                                     [i + 1.5 * namespace['GROUP_WIDTH'] / 4
                                      for i in range(len(record['xlabels']))])
                    self.assertEqual(list(line.get_ydata()),
                                     [p['estimate'] for p in record['original_tkan']])
                    self.assertIsNone(axis.get_legend())
                    for text in figure.findobj(match=Text):
                        self.assertIsNone(re.search(r'(20|80)\s*ms', text.get_text()))
                    for other in (figure.axes[0], figure.axes[1], figure.axes[3]):
                        self.assertFalse(any(l.get_linestyle() == '--' for l in other.lines))
                finally:
                    plt.close(figure)

    def test_three_dimensional_rtt_preserves_all_288_saved_bin_values(self):
        data = literal(PACKAGE / '05_三场景RTT时间变化.py', 'DATA')
        self.assertEqual(set(data), set(SCENES))
        rows = csv_rows('time-bin-rtt.csv')
        from check_question_rtt import source_data
        adopted = source_data()['success']['spidermap']
        checked = 0
        for scene in SCENES:
            self.assertEqual([int(series['strategy']) for series in data[scene]], [0, 1, 2, 3])
            for series in data[scene]:
                if scene == 'spidermap':
                    expected = adopted[int(series['strategy'])]
                    self.assertEqual(series['x'], expected['x'])
                    for actual, wanted in zip(series['rtt_ms'], expected['rtt_ms']):
                        self.assertAlmostEqual(actual, wanted, delta=1e-9)
                    checked += len(expected['x'])
                    continue
                source = sorted((row for row in rows if row['scene'] == scene
                                 and int(row['strategy']) == int(series['strategy'])),
                                key=lambda row: float(row['bin_start_s']))
                self.assertEqual(len(source), 24)
                self.assertEqual(series['x'], [(float(row['bin_start_s']) +
                                               float(row['bin_end_s'])) / 2 for row in source])
                self.assertEqual(series['rtt_ms'],
                                 [float(row['mean_success_rtt_ms'])
                                  if row['mean_success_rtt_ms'] else None for row in source])
                checked += len(source)
        self.assertEqual(checked, 288)
        namespace = runpy.run_path(str(PACKAGE / '05_三场景RTT时间变化.py'))
        figure = namespace['draw']()
        try:
            self.assertEqual(len(figure.axes), 3)
            for axis in figure.axes:
                self.assertEqual(axis.name, '3d')
        finally:
            plt.close(figure)

    def test_all_three_rtt_axis_labels_are_inside_the_exported_image(self):
        namespace = runpy.run_path(str(PACKAGE / '05_三场景RTT时间变化.py'))
        figure = namespace['draw']()
        try:
            figure.canvas.draw()
            renderer = figure.canvas.get_renderer()
            exported = figure.get_tightbbox(renderer).transformed(figure.dpi_scale_trans)
            padding = float(plt.rcParams['savefig.pad_inches']) * figure.dpi
            for axis in figure.axes:
                labels = [text for text in [axis.zaxis.label] + list(axis.texts)
                          if text.get_visible() and text.get_text() == 'Mean successful RTT (ms)']
                self.assertEqual(len(labels), 1)
                extent = labels[0].get_window_extent(renderer)
                self.assertGreaterEqual(extent.x0, exported.x0 - padding)
                self.assertLessEqual(extent.x1, exported.x1 + padding)
                self.assertGreaterEqual(extent.y0, exported.y0 - padding)
                self.assertLessEqual(extent.y1, exported.y1 + padding)
        finally:
            plt.close(figure)

    def test_period_candidate_coverage_matches_saved_probabilities_and_conditions(self):
        import numpy as np
        data = literal(PACKAGE / '01_信标周期预测准确率.py', 'DATA')
        self.assertEqual([p['xlabels'] for p in data['panels']], [[20, 40, 80, 160]] * 3)
        legacy = ROOT / 'data/experiments/paper-figures-followup-20261026'
        pressure = ROOT / 'data/experiments/period-candidate-pressure-20261117'
        specs = {'circle': ('adaptive_candidate_coverage', 60, [85001]),
                 'grid': ('top2_candidate_coverage', 30, [84001, 84002, 84003]),
                 'spidermap': ('adaptive_candidate_coverage', 60, [85001])}
        for panel in data['panels']:
            metric, speed, seeds = specs[panel['scene']]
            self.assertEqual((panel['metric'], panel['speed_kmh'], panel['seeds']), (metric, speed, seeds))
            self.assertEqual(len(panel['series']), 1)
            self.assertEqual(data['panels'][0]['ylabel'], 'Candidate coverage (%)')
            for period, point in zip(panel['xlabels'], panel['series'][0]['points']):
                values, total_n, total_c = [], 0, 0
                for seed in seeds:
                    if panel['scene'] == 'grid':
                        task = 'accuracy-grid-n10-v30-k6000-hello{}-s{}'.format(period, seed)
                        path = legacy / 'analysis/evaluation' / task / 'predictions.jsonl'
                    else:
                        task = 'pressure-{}-n10-v60-k6000-hello{}-s85001'.format(panel['scene'], period)
                        path = pressure / 'analysis/evaluation' / task / 'predictions.jsonl'
                    evaluation = json.loads(path.with_name('evaluation.json').read_text())
                    self.assertEqual(digest(path), evaluation['predictions_sha256'])
                    rows = [json.loads(line) for line in path.open()]
                    selected = [row for row in rows if row['label'] != row['source_rsu_id']]
                    correct = 0
                    for row in selected:
                        ids = row['candidate_rsu_ids']
                        probabilities = np.array([row['probabilities'][row['probability_label_order'].index(k)]
                                                  for k in ids], dtype=np.float32)
                        probabilities /= probabilities.sum()
                        a, b = sorted(range(len(ids)), key=lambda k: -float(probabilities[k]))[:2]
                        dual = metric == 'top2_candidate_coverage' or (
                            float(np.float32(probabilities[a] - probabilities[b])) <= .1 or
                            float(probabilities[b]) >= .1)
                        correct += row['label'] == ids[a] or dual and row['label'] == ids[b]
                    total_n += len(selected)
                    total_c += correct
                    values.append(100 * correct / len(selected))
                self.assertAlmostEqual(point['estimate'], statistics.mean(values), places=10)
                self.assertEqual(point['repetitions'], len(seeds))
                self.assertEqual(point['sample_count_total'], total_n)
                self.assertEqual(point['correct_count_total'], total_c)
                if len(seeds) == 1:
                    self.assertIsNone(point['run_sd'])
                else:
                    self.assertAlmostEqual(point['run_sd'], statistics.stdev(values), places=10)

    def test_period_official_tables_and_question_remove_special_neural_encoding_claims(self):
        question = (ROOT / 'docs/ai/问题.md').read_text()
        markdown = (PACKAGE / '仿真图.md').read_text()
        for document in (question, markdown):
            self.assertIn('| 20 | 96.10% | 91.69% | 36.06% |', document)
            self.assertIn('| 160 | 71.43% | 82.80% | 24.57% |', document)
            self.assertIn('Top-2', document)
            self.assertIn('60 km/h', document)
            self.assertIn('30 km/h', document)
            self.assertIn('85001', document)
            self.assertIn('84001', document)
        self.assertNotIn('四档共同匹配子集', question)
        for phrase in ('无损紧凑', '神经方案专用', '报文编码优化', 'CBOR', 'VNH1'):
            self.assertNotIn(phrase, question)
        self.assertIn('![Period候选覆盖率](仿真图填充/01_信标周期预测准确率.png)', question)

    def test_two_state_tables_preserve_time_means_and_network_peak_summaries(self):
        data = literal(PACKAGE / '02_状态表规模.py', 'DATA')
        lookup = {(row['scenario'], int(row['vehicles']), row['metric']): row
                  for row in csv_rows('state-summary.csv') if row['rsu_id'] == 'network'}
        seen = set()
        for panel in data['panels']:
            self.assertEqual(panel['xlabels'], [5, 10, 15, 20])
            for series in panel['series']:
                for vehicles, actual in zip(panel['xlabels'], series['points']):
                    key = (panel['scene'], vehicles, series['field'])
                    row = lookup[key]
                    self.assertEqual(actual['estimate'], float(row['mean']))
                    self.assertEqual(actual['run_sd'], float(row['sd']))
                    self.assertEqual(actual['repetitions'], int(row['n_runs']))
                    self.assertEqual(actual['repetitions'], 3)
                    self.assertEqual(len(series['points']), 4)
                    self.assertNotIn(key, seen)
                    seen.add(key)
        self.assertEqual(seen, {(scene, vehicles, field) for scene in SCENES
                                for vehicles in (5, 10, 15, 20)
                                for field in ('cache_vehicle_entries_mean', 'cache_vehicle_entries_peak',
                                              'cache_name_entries_mean', 'cache_name_entries_peak')})

    def test_registration_and_delta_use_only_default_period_and_correct_phases(self):
        data = literal(PACKAGE / '03_注册与更新报文大小.py', 'DATA')
        rows = csv_rows('hello-size-points.csv')
        self.assertEqual(len(data['panels']), 1)
        panel = data['panels'][0]
        self.assertEqual(panel['metric'], 'hello_wire_bytes')
        self.assertEqual(panel['xlabels'], ['Circle', 'Grid', 'Spider'])
        seen = set()
        for series in panel['series']:
            category = series['field']
            phase = {'registration': 'startup', 'delta': 'measurement'}[category]
            self.assertEqual(series['phase'], phase)
            self.assertEqual(len(series['points']), 3)
            for scene, actual in zip(SCENES, series['points']):
                selected = [row for row in rows if row['scenario'] == scene
                            and int(row['hello_interval_ms']) == 20
                            and row['category'] == category and row['phase'] == phase]
                self.assertEqual({int(row['seed_family']) for row in selected}, {84001, 84002, 84003})
                self.assertMeanSd(actual, [float(row['wire_bytes_mean']) for row in selected], 3)
                self.assertNotIn((scene, category), seen)
                seen.add((scene, category))
        self.assertEqual(seen, {(scene, category) for scene in SCENES
                                for category in ('registration', 'delta')})

    def test_inference_keeps_saved_five_process_statistics_and_microsecond_units(self):
        data = literal(PACKAGE / '04_TKAN推理时延.py', 'DATA')
        rows = csv_rows('inference-processes.csv')
        self.assertEqual(len(data['panels']), 2)
        unit_labels = [panel['ylabel'] for panel in data['panels'] if panel['ylabel']]
        self.assertTrue(unit_labels, 'A shared inference-time axis still requires a unit label.')
        for label in unit_labels:
            self.assertTrue('microseconds' in label or 'us' in label or 'μs' in label
                            or 'µs' in label or r'\mu' in label, label)
        seen = set()
        for panel in data['panels']:
            statistic = panel['metric']
            self.assertIn(statistic, ('median_us', 'p95_us'))
            self.assertEqual(panel['xlabels'], ['Circle', 'Grid', 'Spider'])
            for series in panel['series']:
                operation = series['field']
                self.assertEqual(series['statistic'], statistic)
                self.assertEqual(len(series['points']), 3)
                for scene, actual in zip(SCENES, series['points']):
                    selected = [row for row in rows if row['scenario'] == scene
                                and row['operation'] == operation]
                    self.assertEqual({int(row['repetition']) for row in selected}, {1, 2, 3, 4, 5})
                    self.assertMeanSd(actual, [float(row[statistic]) for row in selected], 5)
                    self.assertNotIn((scene, statistic, operation), seen)
                    seen.add((scene, statistic, operation))
        self.assertEqual(seen, {(scene, statistic, operation) for scene in SCENES
                                for statistic in ('median_us', 'p95_us')
                                for operation in ('forward', 'controller_compute')})

    def test_supplement_provenance_matches_the_sealed_table_hashes(self):
        for name, source in zip(SUPPLEMENTS[:4], ('accuracy-summary.csv', 'state-summary.csv',
                                                'hello-size-points.csv', 'inference-processes.csv')):
            provenance = literal(PACKAGE / (name + '.py'), 'PROVENANCE')
            expected = (PACKAGE / '周期候选覆盖率逐轮数据.csv'
                        if name == SUPPLEMENTS[0] else SOURCE / source)
            self.assertEqual((ROOT / provenance['source_table']).resolve(), expected.resolve())
            self.assertEqual(provenance['source_sha256'], digest(expected))

    def test_all_figure_text_is_english_and_all_legend_labels_are_final(self):
        for name in NAMES:
            with self.subTest(figure=name):
                namespace = runpy.run_path(str(PACKAGE / (name + '.py')))
                figure = namespace['draw']()
                try:
                    for text in figure.findobj(match=Text):
                        value = text.get_text()
                        self.assertIsNone(re.search(r'[\u3400-\u9fff]', value), value)
                        self.assertNotIn('Proposed', value)
                finally:
                    plt.close(figure)

    def test_all_figures_copy_individually_and_overwrite_only_own_three_images(self):
        # Audit hooks reject all original-project reads as well as writes.  Merely
        # changing cwd would not expose a hidden absolute-path data dependency.
        with tempfile.TemporaryDirectory(prefix='simulation-fill-independent-') as directory:
            temporary = Path(directory)
            guard = temporary / 'guard'
            guard.mkdir()
            (guard / 'sitecustomize.py').write_text(
                'import os, sys\n'
                'root = ' + repr(str(ROOT)) + '\n'
                'def audit(event, args):\n'
                '    if event != "open" or not args or isinstance(args[0], int):\n'
                '        return\n'
                '    path = os.path.realpath(os.fsdecode(args[0]))\n'
                '    if path == root or path.startswith(root + os.sep):\n'
                '        raise PermissionError("Original project access forbidden: " + path)\n'
                'sys.addaudithook(audit)\n', encoding='utf-8')
            unrelated = temporary / 'unrelated-working-directory'
            unrelated.mkdir()
            environment = dict(os.environ, PYTHONPATH=str(guard), PYTHONDONTWRITEBYTECODE='1',
                               MPLCONFIGDIR=str(temporary / 'matplotlib-cache'))
            for name in NAMES:
                with self.subTest(figure=name):
                    folder = temporary / name
                    folder.mkdir()
                    script = folder / (name + '.py')
                    shutil.copy2(PACKAGE / script.name, script)
                    sentinel = folder / 'another-figure.png'
                    sentinel.write_bytes(b'Unrelated user image must not change.\n')
                    initial = {script.name: digest(script), sentinel.name: digest(sentinel)}
                    expected = set(initial) | {name + '.' + extension for extension in ('png', 'svg', 'pdf')}
                    for repetition in range(2):
                        completed = subprocess.run([sys.executable, str(script)], cwd=str(unrelated),
                                                   env=environment, stdout=subprocess.PIPE,
                                                   stderr=subprocess.STDOUT, text=True, timeout=90)
                        self.assertEqual(completed.returncode, 0, completed.stdout)
                        self.assertEqual({path.name for path in folder.iterdir()}, expected)
                        self.assertEqual({key: digest(folder / key) for key in initial}, initial)
                        png = (folder / (name + '.png')).read_bytes()
                        self.assertEqual(png[:8], b'\x89PNG\r\n\x1a\n')
                        width, height = struct.unpack('>II', png[16:24])
                        self.assertGreater(width, 100)
                        self.assertGreater(height, 100)
                        self.assertTrue((folder / (name + '.pdf')).read_bytes().startswith(b'%PDF-'))
                        self.assertEqual(ET.parse(str(folder / (name + '.svg'))).getroot().tag,
                                         '{http://www.w3.org/2000/svg}svg')
                        for extension in ('png', 'svg', 'pdf'):
                            artifact = folder / (name + '.' + extension)
                            self.assertGreater(artifact.stat().st_mtime, 1)
                            if repetition == 0:
                                os.utime(str(artifact), (1, 1))
                    print('Isolated render twice: ' + name, flush=True)
            self.assertEqual(list(unrelated.iterdir()), [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
