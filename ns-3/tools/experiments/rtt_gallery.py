"""Read-only exploration of saved RTT records; never starts simulation.

Definitions are chosen before inspecting rankings. All four strategies use the
same cohort rule, statistic, aggregation scale, and plotting axes per figure.
"""
import argparse
import ast
from bisect import bisect_left
from collections import defaultdict
import csv
import hashlib
import json
import math
from pathlib import Path
import shutil

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
SCENES = ('circle', 'grid', 'spidermap')
LABELS = dict(circle='圆圈', grid='方阵', spidermap='蜘蛛网')
ALGORITHMS = ('Naive NDN', 'VTDF', 'RTVTDF', 'TKAN-PDF')
START, END = 20_000_000_000, 140_000_000_000


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def literal(path, key):
    for node in ast.parse(path.read_text(encoding='utf-8')).body:
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == key for t in node.targets):
            return ast.literal_eval(node.value)
    raise ValueError('Missing literal: ' + key)


def statistic(values, kind):
    if not values:
        return None
    if kind == 'mean':
        return math.fsum(values) / len(values)
    if kind == 'max':
        return max(values)
    if kind == 'std':
        return float(np.std(values, ddof=0))
    if kind in ('p50', 'p90', 'p95', 'p99'):
        return float(np.percentile(values, float(kind[1:])))
    raise ValueError('Unknown statistic: ' + kind)


def aggregate(records, method):
    cohort = method['cohort']
    if cohort not in ('success', 'all', 'common_success',
                      'handover_success', 'handover_all'):
        raise ValueError('Unknown cohort: ' + cohort)
    grouping, width = method['grouping'], method['width']
    if grouping not in ('time', 'records', 'vehicle_records'):
        raise ValueError('Unknown grouping: ' + grouping)
    if width <= 0 or (grouping != 'time' and int(width) != width):
        raise ValueError('Invalid aggregation width')
    weighting = method.get('weighting', 'requests')
    if weighting not in ('requests', 'runs') or (weighting == 'runs' and grouping != 'time'):
        raise ValueError('Invalid weighting')
    selected = []
    for row in records:
        if not START <= row['send_ns'] < END:
            continue
        if cohort in ('success', 'common_success', 'handover_success') and row['outcome'] != 'DATA':
            continue
        if cohort == 'common_success' and not row['common']:
            continue
        if cohort.startswith('handover_') and not row['near_handover']:
            continue
        selected.append(row)
    groups, x = [], []
    if grouping == 'time':
        step = round(width * 1e9)
        if (END - START) % step:
            raise ValueError('Time bins must exactly tile the measurement window')
        groups = [[] for _ in range((END - START) // step)]
        for row in selected:
            groups[(row['send_ns'] - START) // step].append(row)
        x = [(START + (i + .5) * step) / 1e9 for i in range(len(groups))]
    else:
        key = (lambda r: (r['seed'], r['node'], r['send_ns'], r['sequence'])) if (
            grouping == 'vehicle_records') else (
            lambda r: (r['send_ns'], r['seed'], r['node'], r['sequence']))
        selected.sort(key=key)
        groups = [selected[i:i + int(width)] for i in range(0, len(selected), int(width))]
        x = [math.fsum(r['send_ns'] / 1e9 for r in group) / len(group) for group in groups]
        if grouping == 'vehicle_records':
            ordered = sorted(zip(x, groups), key=lambda item: item[0])
            x, groups = [t[0] for t in ordered], [t[1] for t in ordered]
    y, n, run_n = [], [], []
    for group in groups:
        per_run = defaultdict(list)
        for row in group:
            per_run[row['seed']].append(row['rtt_ns'] / 1e6)
        if weighting == 'runs':
            per_run_values = [statistic(v, method['statistic']) for v in per_run.values()]
            value = statistic(per_run_values, 'mean')
        else:
            value = statistic([r['rtt_ns'] / 1e6 for r in group], method['statistic'])
        y.append(value)
        n.append(len(group))
        run_n.append(len(per_run))
    return dict(x=x, y=y, n=n, run_n=run_n, selected=len(selected))


def methods():
    result = []

    def add(title, cohort, grouping='time', width=5, stat='mean', weighting='requests'):
        result.append(dict(id='M{:02d}'.format(len(result) + 1), title=title,
                           cohort=cohort, grouping=grouping, width=width,
                           statistic=stat, weighting=weighting))

    for cohort, name in (('success', '成功请求RTT'), ('all', '全部请求终态耗时')):
        for seconds in (2, 5, 10):
            add('{}：{}秒分箱均值'.format(name, seconds), cohort, width=seconds)
    for stat in ('p50', 'p90', 'p95', 'p99', 'max'):
        add('成功请求RTT：5秒分箱{}'.format(stat.upper()), 'success', stat=stat)
    for stat in ('p90', 'p95'):
        add('成功请求RTT：2秒分箱{}'.format(stat.upper()), 'success', width=2, stat=stat)
    for stat in ('p50', 'p90', 'p95'):
        add('全部请求终态耗时：5秒分箱{}'.format(stat.upper()), 'all', stat=stat)
    for cohort, name in (('success', '成功请求RTT'), ('all', '全部请求终态耗时')):
        for count in (20, 40, 80, 160):
            add('{}：时间排序每{}条均值'.format(name, count), cohort,
                grouping='records', width=count)
    for cohort, name in (('success', '成功请求RTT'), ('all', '全部请求终态耗时')):
        for count in (40, 80):
            add('{}：车辆拼接每{}条均值'.format(name, count), cohort,
                grouping='vehicle_records', width=count)
    for cohort, name in (('success', '成功请求RTT'), ('all', '全部请求终态耗时')):
        add('{}：5秒分箱标准差'.format(name), cohort, stat='std')
    for cohort, name in (('handover_success', '成功请求RTT'),
                         ('handover_all', '全部请求终态耗时')):
        add('参考切换前后1秒{}：2秒分箱均值'.format(name), cohort, width=2)
    for seconds in (2, 5):
        add('四算法共同成功请求：{}秒分箱RTT均值'.format(seconds),
            'common_success', width=seconds)
    for cohort, name in (('success', '成功请求RTT'), ('all', '全部请求终态耗时')):
        add('{}：5秒分箱各运行等权均值'.format(name), cohort, weighting='runs')
    return result


def read_sources():
    source_script = ROOT / 'docs/ai/新问题图片/问题图片/03_平均RTT_三维.py'
    provenance = literal(source_script, 'PROVENANCE')
    records = defaultdict(list)
    generated_by_run, source_records, handovers = {}, [], {}
    for source in provenance['sources']:
        path, manifest_path = ROOT / source['path'], ROOT / source['manifest']
        if sha(path) != source['sha256'] or sha(manifest_path) != source['manifest_sha256']:
            raise ValueError('Source digest changed: ' + str(path))
        manifest = json.loads(manifest_path.read_text())
        generated, terminal = {}, {}
        with path.open(newline='') as stream:
            for row in csv.DictReader(stream):
                request = row['request_id']
                if row['event'] == 'GENERATED':
                    if request in generated:
                        raise ValueError('Duplicate generated request')
                    generated[request] = row
                elif row['event'] in ('DATA', 'TIMEOUT'):
                    if request in terminal:
                        raise ValueError('Duplicate terminal request')
                    terminal[request] = row
                else:
                    raise ValueError('Unexpected event in the selected historical sources')
        if generated.keys() != terminal.keys() or len(generated) != 6000:
            raise ValueError('Source request cohort is not closed')
        scene, strategy, seed = source['scene'], source['strategy'], source['seed']
        signature = {}
        for request, row in terminal.items():
            sent, ended = int(row['send_ns']), int(row['time_ns'])
            initial = generated[request]
            if not START <= sent < END or int(initial['time_ns']) != sent:
                raise ValueError('Invalid request generation time')
            if any(initial[k] != row[k] for k in ('name', 'send_ns', 'vehicle_id', 'node_id', 'sequence')):
                raise ValueError('Request identity changed')
            if not sent <= ended <= sent + 3_000_000_000:
                raise ValueError('Invalid terminal time')
            if row['event'] == 'TIMEOUT' and ended != sent + 3_000_000_000:
                raise ValueError('Unexpected historical timeout duration')
            signature[request] = (sent, row['name'], row['vehicle_id'])
            records[(scene, strategy)].append(dict(
                request=request, seed=seed, send_ns=sent, rtt_ns=ended - sent,
                vehicle=row['vehicle_id'], node=int(row['node_id']),
                sequence=int(row['sequence']), outcome=row['event']))
        generated_by_run[(scene, seed, strategy)] = signature
        source_record = dict(source)
        mobility = manifest_path.parent / 'raw/mobility-events.csv'
        if sha(mobility) != manifest['artifact_hashes']['raw/mobility-events.csv']:
            raise ValueError('Mobility digest changed')
        source_record.update(mobility=str(mobility.relative_to(ROOT)), mobility_sha256=sha(mobility))
        source_records.append(source_record)
        if strategy == 0:
            # Common reference mask: the same native-association events select
            # requests for all four strategies, avoiding algorithm-specific cohorts.
            times, last = defaultdict(list), {}
            with mobility.open(newline='') as stream:
                for row in csv.DictReader(stream):
                    vehicle, rsu = row['vehicle_id'], int(row['rsu_id'])
                    if row['event'] in ('SAMPLE', 'ASSOCIATION') and rsu >= 0:
                        if row['event'] == 'ASSOCIATION' and last.get(vehicle, -1) >= 0 and last[vehicle] != rsu:
                            times[vehicle].append(int(row['time_ns']))
                        last[vehicle] = rsu
            handovers[(scene, seed)] = times
    for scene in SCENES:
        for seed in provenance['seeds'][scene] if isinstance(provenance['seeds'][scene], list) else [provenance['seeds'][scene]]:
            reference = generated_by_run[(scene, seed, 0)]
            if any(generated_by_run[(scene, seed, s)] != reference for s in range(1, 4)):
                raise ValueError('Algorithms have different generated request schedules')
            success_sets = [set(r['request'] for r in records[(scene, s)]
                                if r['seed'] == seed and r['outcome'] == 'DATA') for s in range(4)]
            common = set.intersection(*success_sets)
            for strategy in range(4):
                for row in records[(scene, strategy)]:
                    if row['seed'] != seed:
                        continue
                    row['common'] = row['request'] in common
                    times = handovers[(scene, seed)][row['vehicle']]
                    i = bisect_left(times, row['send_ns'])
                    row['near_handover'] = any(abs(times[j] - row['send_ns']) <= 1_000_000_000
                                               for j in (i - 1, i) if 0 <= j < len(times))
    total = sum(map(len, records.values()))
    successes = sum(r['outcome'] == 'DATA' for rows in records.values() for r in rows)
    if (total, successes) != (168000, 71510):
        raise ValueError('Source totals changed')
    return records, dict(source_script=str(source_script.relative_to(ROOT)),
                         source_script_sha256=sha(source_script), sources=source_records,
                         total_requests=total, successes=successes,
                         timeouts=total - successes, seeds=provenance['seeds'])


def write_csv(path, rows):
    with path.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def publish(output):
    if output.exists():
        raise ValueError('Use a new output directory to protect previous galleries')
    definitions = methods()  # Freeze definitions before looking at any results.
    records, provenance = read_sources()
    figures, csv_rows, variability = [], [], []
    for method in definitions:
        for scene in SCENES:
            series = []
            for strategy in range(4):
                values = aggregate(records[(scene, strategy)], method)
                values['strategy'] = strategy
                series.append(values)
                for i, (x, y, n, runs) in enumerate(zip(values['x'], values['y'], values['n'], values['run_n'])):
                    csv_rows.append(dict(method=method['id'], scene=scene, strategy=strategy,
                                         point=i, time_s=x, value_ms=y, requests=n, runs=runs))
                finite = [y for y in values['y'] if y is not None]
                differences = [abs(b - a) for a, b in zip(values['y'], values['y'][1:])
                               if a is not None and b is not None]
                variability.append(dict(method=method['id'], scene=scene, algorithm=ALGORITHMS[strategy],
                    selected_requests=values['selected'], finite_points=len(finite),
                    missing_points=len(values['y']) - len(finite),
                    minimum_ms=min(finite) if finite else None,
                    maximum_ms=max(finite) if finite else None,
                    plotted_point_sd_ms=statistic(finite, 'std'),
                    plotted_point_mean_ms=statistic(finite, 'mean'),
                    mean_adjacent_absolute_change_ms=statistic(differences, 'mean')))
            figures.append(dict(id=method['id'] + '_' + scene, scene=scene,
                                method=method, series=series))
    output.mkdir(parents=True)
    payload = dict(methods=definitions, figures=figures, provenance=provenance)
    (output / '绘图数据.json').write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False,
                                                        separators=(',', ':')) + '\n')
    write_csv(output / '逐点数据.csv', csv_rows)
    write_csv(output / '波动与峰值.csv', variability)
    shutil.copyfile(Path(__file__).with_name('rtt_gallery_plot.py'), output / '作图.py')
    write_markdown(output, definitions, provenance)
    return payload


def write_markdown(output, definitions, provenance):
    intro = ('# RTT统计口径与聚合尺度对比\n\n'
             '日期：2026-11-30。36种固定方法 × 三场景，共108张三维图；每张保留四种算法。'
             '所有结果均展示，不按波动或算法排序筛选。原问题页和预览PNG保持。\n\n'
             '[圆圈单独浏览](圆圈.md) · [方阵单独浏览](方阵.md) · [蜘蛛网单独浏览](蜘蛛网.md) · '
             '[统计方法与来源](统计方法与来源.md) · [波动与峰值数表](波动与峰值.csv)\n\n'
             '图中数值为原始毫秒，同一张图的四算法共用坐标刻度。空箱留缺口，未填0、未裁剪峰值。'
             '“终态耗时”包含失败等待；“标准差”表示箱内波动，不能当作平均RTT。'
             '成功请求口径也不代表交付率。\n\n'
             '重画全部：`python3.8 作图.py`；单张示例：`python3.8 作图.py --method M01 --scene circle`。'
             '脚本只读取本目录绘图数据，只输出PNG；默认200 dpi，可加 `--dpi 300`。\n\n')
    index = '|编号|方法|圆圈|方阵|蜘蛛网|\n|---|---|---|---|---|\n'
    for m in definitions:
        index += '|{}|{}|[查看](圆圈.md#{})|[查看](方阵.md#{})|[查看](蜘蛛网.md#{})|\n'.format(
            m['id'], m['title'], m['id'], m['id'], m['id'])
    full = intro + index + '\n'
    for m in definitions:
        full += '## {} {}\n\n'.format(m['id'], m['title'])
        for scene in SCENES:
            full += '**{}**\n\n![{} {}](png/{}_{}.png)\n\n'.format(
                LABELS[scene], LABELS[scene], m['title'], m['id'], scene)
    (output / '图集.md').write_text(full)
    (output / 'README.md').write_text(intro + '[查看完整三场景图集](图集.md)\n\n' + index)
    for scene in SCENES:
        text = '# {}：RTT统计口径对比\n\n[返回索引](README.md) · [方法与来源](统计方法与来源.md)\n\n'.format(LABELS[scene])
        text += '四条曲线采用相同统计方法和尺度；每节可直接用编号重画。全部36种结果保留。\n\n'
        for m in definitions:
            text += '<a id="{}"></a>\n\n## {} {}\n\n![{} {}](png/{}_{}.png)\n\n'.format(
                m['id'], m['id'], m['title'], LABELS[scene], m['title'], m['id'], scene)
        (output / (LABELS[scene] + '.md')).write_text(text)
    (output / '统计方法与来源.md').write_text('''# 统计方法与来源

这是探索性图集，目的是比较定义和聚合尺度对视觉波动的影响，不预设四算法的高低顺序。将来选图时应连同编号、定义和样本数保留，不能把不同场景/算法的不同口径拼成统一指标，也不能以选中的外观替代独立实验结论。

## 数据与原始定义

使用既有28轮baseline请求日志：Circle种子23001、Grid23009；Spider为2026-11-03保存的16.5dBm独立种子93001～93005。每轮10车、6000请求，生成窗口[20,140)秒。三场景的重复次数不同，原设置不更改。

共168000请求，71510个DATA、96490个TIMEOUT。每条耗时=(终态time_ns-send_ns)/1e6，超时实际等待均为3000ms。成功口径仅取DATA；全部请求口径包含DATA与TIMEOUT，因此应称为“终态耗时/请求等待时间”，不能误称为成功Data RTT。原始路径、种子、请求日志/manifest/mobility SHA256完整记录在绘图数据.json中；读取时逐项验证，绝不重新运行仿真、训练或神经推理。

## 聚合与分位数

- 固定时间箱：按发送时刻归箱，箱为左闭右开，横轴为箱中心；即使结束发生在箱外也归于原发送箱。不同算法使用同一组时间边界。每箱空样本为null，PNG断线，不补0、不插值。
- 固定条数（时间排序）：先按口径选请求，再按发送时间/种子/节点/序号排序，每20/40/80/160条求两列算术均值。尾部不足一组保留。各算法成功数不同，成功口径的组不代表同一批请求或同一时间跨度。Spider将五轮混合后按时间排序。
- 车辆拼接：先按种子/节点/发送时间/序号形成输入，再每40/80条平均，最后按组平均发送时间排序。遵循旧Spider“拼接→聚合→排序”的结构；可能跨车辆、种子边界，也可能在同一时段产生多个点。这不是固定时间平滑。对全部三场景均一致应用。未启用旧Circle聚合后<3000ms过滤，保留全超时组和真实尖峰。
- P50/P90/P95/P99用NumPy线性插值分位数；MAX为箱内最大值。大量超时可能令全部请求的高分位数恒为3000ms，这是真实分布特点，保留不删除。少样本分位数在逐点CSV中可核对n，不能用空箱伪造低RTT。
- 标准差为每箱总体标准差（ddof=0），单位ms，描述请求耗时离散程度，不是RTT均值或误差线。峰值更低和波动更小是不同评价维度。
- 默认合并请求：每箱对所选种子全部请求计算。另提供每运行等权：先各轮每箱计算均值，再平均有样本的运行；空运行不补0，参与运行数记录为run_n。Circle/Grid单种子两者应相同，Spider可能不同。

## 条件口径

- 切换前后1秒：使用同场景同种子的Naive策略mobility日志中ASSOCIATION的有效RSU改变作为公共参考，按车辆匹配，选择发送时刻距离参考事件不超过1秒的请求，再做2秒分箱；四算法使用同一参考掩码。这里沿用现有汇总器的“最近有效RSU”定义：-1无效状态不清除上一次有效站，因此断联后关联到不同站也可计为切换。该事件是协议关联改变，不是物理盲区或真值站切换的完全观测。成功版本再取DATA，全部请求版本保留失败等待。不能从这组图推导全部请求成功率。
- 四算法共同成功：按场景/种子/request_id配对，核对名称、车辆和发送时刻一致，仅保留四算法均DATA的请求。所有算法使用相同请求集合，但这会排除至少一种算法失败的困难请求，属于条件比较，不能代表总体交付表现。不同种子不互相配对。

## 图形和数表

每种方法都画三个场景、全部四种算法，保持当前RTT图集的颜色、实心标记和27°/-58°视角。每张图的四条曲线共用真实ms轴，从0开始；不对单个算法归一化、平移、裁剪或加不同平滑。图形的z轴上限仅随该图真实最大值自动扩展，换方法会改变范围，比较时应看刻度。

逐点数据.csv保留每点时间、值、请求数和参与种子数。波动与峰值.csv包含绘图点数、最大/最小、绘图点标准差和相邻有效点变化幅度；这些是图形描述量，点间相关，不能作为独立重复实验显著性检验。空箱之间不计算相邻变化。所有方法结果均保留，没有按“更像旧图”的程度自动筛选或设定结论。
''')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    payload = publish(args.output.resolve())
    print('Published {} definitions, {} figures; use the generated 作图.py to render PNG.'.format(
        len(payload['methods']), len(payload['figures'])))


if __name__ == '__main__':
    main()
