"""Explore common aggregation and smoothing rules starting from M25."""
import argparse
import copy
import csv
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import shutil

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
SCENES = ('circle', 'grid', 'spidermap')
LABELS = dict(circle='圆圈', grid='方阵', spidermap='蜘蛛网')
ALGORITHMS = ('Naive NDN', 'VTDF', 'RTVTDF', 'TKAN-PDF')


def weighted(values, counts):
    total = sum(counts)
    return math.fsum(v * n for v, n in zip(values, counts)) / total if total else None


def refine_series(series, kind, width):
    result = copy.deepcopy(series)
    if kind not in ('time_weighted', 'rolling_weighted', 'rolling_median', 'centered'):
        raise ValueError('Unknown operation: ' + kind)
    if kind == 'centered':
        valid = [(v, n) for v, n in zip(series['y'], series['n']) if v is not None]
        center = weighted([v for v, _ in valid], [n for _, n in valid])
        result['center_ms'] = center
        result['y'] = [None if v is None else v - center for v in series['y']]
        return result
    if kind == 'time_weighted':
        if width <= 0 or (120 / width) % 1:
            raise ValueError('Time width must tile the measurement interval')
        size = int(120 / width)
        groups = [[] for _ in range(size)]
        for x, y, n in zip(series['x'], series['y'], series['n']):
            if 20 <= x < 140 and y is not None:
                groups[int((x - 20) // width)].append((y, n))
        result.update(x=[20 + (i + .5) * width for i in range(size)],
                      y=[weighted([v for v, _ in g], [n for _, n in g]) for g in groups],
                      n=[sum(n for _, n in g) for g in groups],
                      run_n=None)
        return result
    if width <= 0 or int(width) != width or width % 2 != 1:
        raise ValueError('Rolling window must be a positive odd integer')
    radius = int(width) // 2
    values, counts = [], []
    for i in range(len(series['x'])):
        support = [(v, n) for v, n in zip(
            series['y'][max(0, i - radius):i + radius + 1],
            series['n'][max(0, i - radius):i + radius + 1]) if v is not None]
        if kind == 'rolling_weighted':
            value = weighted([v for v, _ in support], [n for _, n in support])
        else:
            value = float(np.median([v for v, _ in support])) if support else None
        values.append(value)
        counts.append(sum(n for _, n in support))
    result.update(y=values, n=counts, run_n=None)
    return result


def definitions():
    return [
        dict(id='V00', title='原始M25：车辆拼接每40条均值', kind='regroup', width=40,
             category='baseline', note='Source M25; 40 successful records per group'),
        dict(id='V01', title='增大聚合：车辆拼接每80条均值', kind='regroup', width=80,
             category='aggregation', note='Same cohort; 80 records per group'),
        dict(id='V02', title='增大聚合：车辆拼接每160条均值', kind='regroup', width=160,
             category='aggregation', note='Same cohort; 160 records per group'),
        dict(id='V03', title='增大聚合：车辆拼接每320条均值', kind='regroup', width=320,
             category='aggregation', note='Same cohort; 320 records per group'),
        dict(id='V04', title='M25均值点归入共同2秒箱并按样本数合并', kind='time_weighted', width=2,
             category='aggregation', note='M25 group means aligned to shared 2-s bins; request weighted'),
        dict(id='V05', title='M25均值点归入共同5秒箱并按样本数合并', kind='time_weighted', width=5,
             category='aggregation', note='M25 group means aligned to shared 5-s bins; request weighted'),
        dict(id='V06', title='M25均值点归入共同10秒箱并按样本数合并', kind='time_weighted', width=10,
             category='aggregation', note='M25 group means aligned to shared 10-s bins; request weighted'),
        dict(id='V07', title='处理后：M25相邻3点按样本数加权平滑', kind='rolling_weighted', width=3,
             category='processed', note='Processed display: centered 3-point weighted moving average'),
        dict(id='V08', title='处理后：M25相邻5点按样本数加权平滑', kind='rolling_weighted', width=5,
             category='processed', note='Processed display: centered 5-point weighted moving average'),
        dict(id='V09', title='处理后：M25相邻3点中位数平滑', kind='rolling_median', width=3,
             category='processed', note='Processed display: centered 3-point median of M25 means'),
        dict(id='V10', title='处理后：M25相邻5点中位数平滑', kind='rolling_median', width=5,
             category='processed', note='Processed display: centered 5-point median of M25 means'),
        dict(id='V11', title='处理后：V05去均值，仅比较波动', kind='centered', width=None,
             category='deviation', note='Processed display: V05 minus each curve request-weighted mean'),
    ]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_aggregate():
    spec = importlib.util.spec_from_file_location('rtt_gallery', Path(__file__).with_name('rtt_gallery.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.aggregate


def read_inputs(gallery):
    data = json.loads(gallery.read_text())
    sources = data['provenance']['sources']
    records = {(scene, strategy): [] for scene in SCENES for strategy in range(4)}
    source_counts = []
    for source in sources:
        path, manifest = ROOT / source['path'], ROOT / source['manifest']
        if sha(path) != source['sha256'] or sha(manifest) != source['manifest_sha256']:
            raise ValueError('Historical source digest changed')
        with path.open(newline='') as stream:
            raw = list(csv.DictReader(stream))
        starts = {r['request_id']: r for r in raw if r['event'] == 'GENERATED'}
        terminal = [r for r in raw if r['event'] in ('DATA', 'TIMEOUT')]
        if len(starts) != 6000 or len(terminal) != 6000 or len({r['request_id'] for r in terminal}) != 6000:
            raise ValueError('Invalid historical cohort')
        selected = 0
        for row in terminal:
            initial = starts[row['request_id']]
            send, end = int(row['send_ns']), int(row['time_ns'])
            if send != int(initial['time_ns']) or not 20_000_000_000 <= send < 140_000_000_000:
                raise ValueError('Unexpected source window')
            if not send <= end <= send + 3_000_000_000:
                raise ValueError('Invalid source delay')
            if row['event'] != 'DATA':
                continue
            selected += 1
            records[(source['scene'], source['strategy'])].append(dict(
                seed=source['seed'], node=int(row['node_id']), send_ns=send,
                sequence=int(row['sequence']), rtt_ns=end - send, outcome='DATA'))
        source_counts.append(dict(scene=source['scene'], seed=source['seed'],
                                  strategy=source['strategy'], selected=selected))
    if sum(map(len, records.values())) != 71510:
        raise ValueError('Saved success totals changed')
    original = {r['scene']: r for r in data['figures'] if r['method']['id'] == 'M25'}
    aggregate = load_aggregate()
    for scene in SCENES:
        for strategy in range(4):
            current = aggregate(records[(scene, strategy)], original[scene]['method'])
            current['strategy'] = strategy
            if current != original[scene]['series'][strategy]:
                raise ValueError('Recomputed M25 baseline differs: ' + scene)
    return records, original, dict(gallery=str(gallery.relative_to(ROOT)), gallery_sha256=sha(gallery),
                                   sources=sources, source_counts=source_counts,
                                   source_total_requests=168000, selected_success_requests=71510)


def publish(output):
    if output.exists():
        raise ValueError('Choose a new output directory')
    methods = definitions()
    gallery = ROOT / 'docs/ai/RTT统计口径对比_20261130/绘图数据.json'
    records, baseline, provenance = read_inputs(gallery)
    aggregate = load_aggregate()
    figures, rows, summary = [], [], []
    for method in methods:
        for scene in SCENES:
            series = []
            for strategy in range(4):
                source = baseline[scene]['series'][strategy]
                if method['kind'] == 'regroup':
                    m = dict(baseline[scene]['method'], width=method['width'])
                    values = aggregate(records[(scene, strategy)], m)
                    values['strategy'] = strategy
                elif method['kind'] == 'centered':
                    aligned = refine_series(source, 'time_weighted', 5)
                    values = refine_series(aligned, 'centered', None)
                else:
                    values = refine_series(source, method['kind'], method['width'])
                series.append(values)
                finite = [v for v in values['y'] if v is not None]
                adjacent = [abs(b - a) for a, b in zip(values['y'], values['y'][1:])
                            if a is not None and b is not None]
                summary.append(dict(variant=method['id'], scene=scene, algorithm=ALGORITHMS[strategy],
                    source_requests=values['selected'], points=len(finite),
                    minimum_ms=min(finite) if finite else None, maximum_ms=max(finite) if finite else None,
                    point_std_ms=float(np.std(finite)) if finite else None,
                    mean_adjacent_change_ms=math.fsum(adjacent) / len(adjacent) if adjacent else None,
                    center_ms=values.get('center_ms')))
                for i, (x, y, n) in enumerate(zip(values['x'], values['y'], values['n'])):
                    rows.append(dict(variant=method['id'], scene=scene, strategy=strategy,
                                     point=i, time_s=x, value_ms=y, support_requests=n))
            figures.append(dict(id=method['id'] + '_' + scene, scene=scene, method=method, series=series))
    output.mkdir(parents=True)
    (output / '绘图数据.json').write_text(json.dumps(dict(methods=methods, figures=figures,
        provenance=provenance), ensure_ascii=False, allow_nan=False, separators=(',', ':')) + '\n')
    for name, content in [('逐点数据.csv', rows), ('波动与峰值.csv', summary)]:
        with (output / name).open('w', newline='', encoding='utf-8') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(content[0]))
            writer.writeheader()
            writer.writerows(content)
    shutil.copyfile(Path(__file__).with_name('m25_refinement_plot.py'), output / '作图.py')
    write_markdown(output, methods)
    return figures


def write_markdown(output, methods):
    intro = '''# M25聚合与波动修订对比

只围绕原M25（成功请求按车辆拼接每40条均值）比较12种版本，三场景四算法，共36张PNG。V00保留原M25，尤其保留你满意的方阵参考；全部版本使用同一批请求和统一规则，不按期望算法顺序筛选结果。

[圆圈单独浏览](圆圈.md) · [方阵单独浏览](方阵.md) · [蜘蛛网单独浏览](蜘蛛网.md) · [完整图集](图集.md) · [处理方法与来源](处理方法与来源.md) · [波动数表](波动与峰值.csv)

建议先比较V04～V06：把相近时间的M25均值点合并后再连线，减少车辆/种子交织。V07～V10是明确标注的曲线平滑；V11去均值后只看波动，纵轴不再是绝对RTT，不能据此判断哪个算法时延更低。圆圈原数据中RTVTDF、TKAN的均值高于VTDF，平滑不会自动把这个关系反转。

脚本只输出PNG：`python3.8 作图.py`；单张示例：`python3.8 作图.py --variant V05 --scene circle`。可加`--dpi 300`。运行只读本目录绘图数据.json，不访问原项目或启动实验。

'''
    table = '|编号|版本|圆圈|方阵|蜘蛛网|\n|---|---|---|---|---|\n'
    for m in methods:
        table += '|{}|{}|[查看](圆圈.md#{})|[查看](方阵.md#{})|[查看](蜘蛛网.md#{})|\n'.format(m['id'],m['title'],m['id'],m['id'],m['id'])
    (output / 'README.md').write_text(intro + table)
    full = intro + table + '\n'
    for m in methods:
        full += '## {} {}\n\n'.format(m['id'],m['title'])
        for scene in SCENES:
            full += '**{}**\n\n![{} {}](png/{}_{}.png)\n\n'.format(LABELS[scene],LABELS[scene],m['id'],m['id'],scene)
    (output / '图集.md').write_text(full)
    for scene in SCENES:
        text = '# {}：M25修订对比\n\n[返回索引](README.md) · [方法与来源](处理方法与来源.md)\n\n'.format(LABELS[scene])
        for m in methods:
            text += '<a id="{}"></a>\n\n## {} {}\n\n![{} {}](png/{}_{}.png)\n\n'.format(m['id'],m['id'],m['title'],LABELS[scene],m['id'],m['id'],scene)
        (output / (LABELS[scene] + '.md')).write_text(text)
    (output / '处理方法与来源.md').write_text('''# 处理方法与来源

日期：2026-11-30。本次只在新目录生成探索版本，未更改现有问题页、选定图片或原108张图集。源为保存的28轮baseline：Circle23001、Grid23009、Spider16.5dBm独立93001～93005。生成窗口[20,140)秒；共168000请求，其中71510个成功DATA，本图集仅采用这些成功请求，不包含TIMEOUT。原始路径、请求/manifest SHA256和逐轮成功数在绘图数据.json中；读取逐一核对。三场景重复数不同，不将其当同等稳健性证据。

## M25本身

先选DATA，再按种子/节点/发送时刻/请求序号排列，每40条同时平均生成时刻和真实RTT，末尾不足40条保留。然后按组平均发送时刻排序绘图。一个组可能跨车辆或种子边界；不同车辆/种子生成的均值点可能集中于相近时间，按时间直接连接会形成往复尖峰。V00从原请求重算并与已发布M25的全部数据、组大小和种子支持数逐项比对。

成功请求RTT是条件统计。Naive可能因高时延请求失败而只留下低时延成功样本，低成功RTT不代表交付更好。不能通过隐藏失败、偏移单个算法或删除个别峰值将其改造成预设排序。本次不做算法专属删点、偏移、限幅或不同尺度平滑。

## 12个版本

- V00为原M25，V01/V02/V03从原始成功请求重新按80/160/320条聚合，不是对尾组均值无权再平均。所有算法用相同条数，全部成功请求保留。
- V04/V05/V06先保留M25组，将组平均发送时间归入左闭右开的共同2/5/10秒箱；用各组原成功请求数n对RTT均值加权。横轴为箱中心，空箱留缺口。这是M25组级重聚合，组内原请求可能跨越时间箱边界，不等同于逐请求直接按时间归箱。
- V07/V08在M25按平均时间排序的点序列上做居中3/5点样本数加权移动平均，边界使用可得部分窗口；窗口重叠，同一源请求可能支持多个绘图点。这是处理后的展示平滑，不代表新的独立实验或新样本；x不变。
- V09/V10在同样序列上做居中3/5点中位数平滑，边界同上，x不变，点数不删；中位数是局部组均值的中位数，不是新原始样本均值，纵轴明确为Smoothed RTT (ms)。所有四算法使用相同规则。中位数处理可压低尖峰，因此图内与标题明确标为Processed display。
- V11从V05各条曲线减去其按源样本数加权的自身均值，保留真实波动形状，中心值记录在CSV；所有算法统一计算，没有手工设定偏移。图内标为Processed display / mean-centered，纵轴RTT deviation (ms)，允许负值，只比较波动，不能当绝对时延或性能提升。圆圈固有RTT水平差异不会因此被当作消失。

## 可比性和交付

每个版本三场景均保留四算法。外观沿用当前配色、实心标记、27°/-58°视角；同图四曲线共用真实ms刻度，所有非去均值图从0起，不裁峰值。不同版本自动适应真实上限，比较时应核对刻度。V07～V11的处理标记在图内和Markdown保留，不能把这些变换当未经加工的原始测量。

逐点数据.csv中support_requests表示该点输入支持请求数，重叠平滑窗口的支持数不可跨点相加当唯一请求数；波动与峰值.csv的source_requests才是该算法唯一源成功请求总数。各点SD和相邻变化是描述绘图形状的量，不是跨种子显著性检验。没有按“更像旧图”删掉不利版本。
''')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    figures = publish(args.output.resolve())
    print('Published {} variants x 3 scenes = {} figure definitions.'.format(len(definitions()),len(figures)))


if __name__ == '__main__':
    main()
