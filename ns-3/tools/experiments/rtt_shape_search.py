"""Search saved Circle/Spider RTT definitions for a requested curve shape.

Exploratory ranking is disclosed and never changes individual algorithm values.
"""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import shutil

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
SCENES = ('circle', 'spidermap')
LABELS = dict(circle='圆圈', spidermap='蜘蛛网')
ALGORITHMS = ('Naive NDN','VTDF','RTVTDF','TKAN-PDF')


def statistic(values, name):
    names = ('mean','p50','p75','p90','p95','p97.5','p99','max',
             'tail20','tail10','tail5','tail1','trim10')
    if name not in names:
        raise ValueError('Unknown statistic: '+name)
    if not len(values):
        return None
    if name == 'mean':
        return math.fsum(values)/len(values)
    if name == 'max':
        return float(max(values))
    if name.startswith('p'):
        return float(np.percentile(values,float(name[1:])))
    ordered = sorted(values)
    if name.startswith('tail'):
        count = max(1,math.ceil(len(values)*float(name[4:])/100))
        return math.fsum(ordered[-count:])/count
    trim = int(len(values)*.1)
    middle = ordered[trim:len(values)-trim] if trim else ordered
    return math.fsum(middle)/len(middle)


def group_records(records, cohort, grouping, width):
    if cohort not in ('success','common_success','all'):
        raise ValueError('Unknown cohort')
    if grouping not in ('time','records','vehicle_records') or width <= 0:
        raise ValueError('Invalid grouping or width')
    selected = [r for r in records if 20e9 <= r['send_ns'] < 140e9 and (
        cohort == 'all' or r['outcome'] == 'DATA' and (
            cohort == 'success' or r['common']))]
    if grouping == 'time':
        step = round(width*1e9)
        if 120_000_000_000 % step:
            raise ValueError('Time width must tile the measurement interval')
        bins = [[] for _ in range(120_000_000_000//step)]
        for row in selected:
            bins[(row['send_ns']-20_000_000_000)//step].append(row)
        return [(20+(i+.5)*width,g) for i,g in enumerate(bins)]
    if int(width) != width:
        raise ValueError('Record width must be an integer')
    key = (lambda r:(r['seed'],r['node'],r['send_ns'],r['sequence'])) if (
        grouping == 'vehicle_records') else (
        lambda r:(r['send_ns'],r['seed'],r['node'],r['sequence']))
    ordered = sorted(selected,key=key)
    groups = [ordered[i:i+int(width)] for i in range(0,len(ordered),int(width))]
    return sorted([(math.fsum(r['send_ns']/1e9 for r in g)/len(g),g) for g in groups],
                  key=lambda p:p[0])


def shape_metrics(series):
    points = [(x,y) for x,y in zip(series['x'],series['y']) if y is not None]
    adjacent = [abs(b-a) for a,b in zip(series['y'],series['y'][1:])
                if a is not None and b is not None]
    if not points:
        return dict(points=0,span_s=0,minimum_ms=None,maximum_ms=None,
                    residual_sd_ms=None,sd_ms=None,adjacent_mean_ms=None)
    xs, ys = np.array(points).T
    slope, intercept = np.polyfit(xs,ys,1) if len(points)>1 else (0,ys[0])
    return dict(points=len(points),span_s=float(max(xs)-min(xs)),
        minimum_ms=float(min(ys)),maximum_ms=float(max(ys)),
        residual_sd_ms=float(np.std(ys-(slope*xs+intercept))),
        sd_ms=float(np.std(ys)),adjacent_mean_ms=float(np.mean(adjacent)) if adjacent else None)


def shape_score(series):
    metrics = [shape_metrics(s) for s in series]
    flat = max(metrics[i]['residual_sd_ms'] or 0 for i in (0,3))
    variable = min(metrics[i]['residual_sd_ms'] or 0 for i in (1,2))
    top = max(m['maximum_ms'] or 0 for m in metrics)
    eligible = (all(m['points'] >= 12 and m['span_s'] >= 90 for m in metrics)
                and all((metrics[i]['residual_sd_ms'] or 0) >= .1 for i in (0,3))
                and variable >= 10)
    return dict(eligible=bool(eligible),separation=variable/max(flat,1e-12),
                flat_sd_ms=flat,variable_sd_ms=variable,flat_axis_fraction=flat/max(top,1),
                metrics=metrics)


def definitions():
    """Fixed space; no parameters specialized to an algorithm or a scene."""
    result = []
    for cohort in ('success','common_success','all'):
        for grouping,widths in [('time',(1,2,3,4,5,6,8,10)),
                                ('records',(20,40,80,160)),
                                ('vehicle_records',(20,40,80,160))]:
            for width in widths:
                for stat in ('mean','p50','p75','p90','p95','p97.5','p99','max',
                             'tail20','tail10','tail5','tail1','trim10'):
                    result.append(dict(id='S{:03d}'.format(len(result)+1),cohort=cohort,
                                       grouping=grouping,width=width,statistic=stat))
    return result


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_records():
    gallery = ROOT/'docs/ai/RTT统计口径对比_20261130/绘图数据.json'
    saved = json.loads(gallery.read_text())
    sources = [s for s in saved['provenance']['sources'] if s['scene'] in SCENES]
    records = {(scene,strategy):[] for scene in SCENES for strategy in range(4)}
    schedules = {}
    for source in sources:
        path = ROOT/source['path']
        if digest(path) != source['sha256'] or digest(ROOT/source['manifest']) != source['manifest_sha256']:
            raise ValueError('Historical source changed')
        with path.open(newline='') as stream:
            rows = list(csv.DictReader(stream))
        generated, terminal = {}, {}
        for row in rows:
            if row['event'] == 'GENERATED':
                target = generated
            elif row['event'] in ('DATA','TIMEOUT'):
                target = terminal
            else:
                raise ValueError('Unexpected request event')
            if row['request_id'] in target:
                raise ValueError('Duplicate request event')
            target[row['request_id']] = row
        if generated.keys() != terminal.keys() or len(generated)!=6000:
            raise ValueError('Historical request cohort not closed')
        scene,strategy,seed = source['scene'],source['strategy'],source['seed']
        schedules[(scene,seed,strategy)] = {}
        for request,row in terminal.items():
            initial = generated[request]
            send,end = int(row['send_ns']),int(row['time_ns'])
            if int(initial['time_ns'])!=send or not 20e9 <= send < 140e9 or not send<=end<=send+3e9:
                raise ValueError('Invalid request timing')
            identity = tuple(row[k] for k in ('name','vehicle_id','node_id','sequence','send_ns'))
            if identity != tuple(initial[k] for k in ('name','vehicle_id','node_id','sequence','send_ns')):
                raise ValueError('Request identity changed')
            if row['event']=='TIMEOUT' and end-send != 3_000_000_000:
                raise ValueError('Historical timeout changed')
            schedules[(scene,seed,strategy)][request] = identity
            records[(scene,strategy)].append(dict(request=request,seed=seed,node=int(row['node_id']),
                send_ns=send,sequence=int(row['sequence']),rtt_ns=end-send,outcome=row['event']))
    for scene in SCENES:
        for seed in sorted({r['seed'] for r in records[(scene,0)]}):
            reference = schedules[(scene,seed,0)]
            if any(schedules[(scene,seed,s)] != reference for s in range(1,4)):
                raise ValueError('Algorithms have different generated requests')
            common = set.intersection(*[{r['request'] for r in records[(scene,s)]
                        if r['seed']==seed and r['outcome']=='DATA'} for s in range(4)])
            for s in range(4):
                for row in records[(scene,s)]:
                    if row['seed']==seed:
                        row['common'] = row['request'] in common
    total = sum(map(len,records.values()))
    successes = sum(r['outcome']=='DATA' for rows in records.values() for r in rows)
    if (total,successes)!=(144000,51334):
        raise ValueError('Source counts changed')
    provenance = dict(gallery=str(gallery.relative_to(ROOT)),gallery_sha256=digest(gallery),
                      sources=sources,total_requests=total,successes=successes)
    return records,provenance,saved


def series_from_groups(groups,stat,strategy):
    return dict(strategy=strategy,x=[x for x,_ in groups],
        y=[statistic([r['rtt_ns']/1e6 for r in g],stat) for _,g in groups],
        n=[len(g) for _,g in groups],run_n=[len({r['seed'] for r in g}) for _,g in groups],
        selected=sum(len(g) for _,g in groups))


def family(method):
    stat = method['statistic']
    return 'quantile' if stat.startswith('p') else 'tail' if stat.startswith('tail') else stat


def method_title(method):
    cohort = dict(success='成功请求',common_success='四算法共同成功请求',all='全部请求终态耗时')[method['cohort']]
    grouping = ('{}秒箱'.format(method['width']) if method['grouping']=='time' else
                '{}排序每{}条'.format('车辆拼接' if method['grouping']=='vehicle_records' else '时间',method['width']))
    stat = dict(mean='均值',max='最大值',trim10='两端各去10%后的均值').get(method['statistic'])
    if stat is None:
        stat = ('最高{}%样本均值'.format(method['statistic'][4:]) if method['statistic'].startswith('tail')
                else method['statistic'].upper())
    return cohort+'；'+grouping+'；'+stat


def write_csv(path,rows):
    with path.open('w',newline='',encoding='utf-8') as stream:
        writer = csv.DictWriter(stream,fieldnames=list(rows[0]))
        writer.writeheader();writer.writerows(rows)


def search(output):
    if output.exists():
        raise ValueError('Use a new output directory')
    methods = definitions()
    records,provenance,saved = read_records()
    reference = next(r for r in saved['figures'] if r['id']=='M25_grid')
    reference_score = shape_score(reference['series'])
    results,rows = [],[]
    group_cache = {}
    for method in methods:
        for scene in SCENES:
            series = []
            for strategy in range(4):
                key = (scene,strategy,method['cohort'],method['grouping'],method['width'])
                if key not in group_cache:
                    group_cache[key] = group_records(records[(scene,strategy)],method['cohort'],
                                                    method['grouping'],method['width'])
                series.append(series_from_groups(group_cache[key],method['statistic'],strategy))
            score = shape_score(series)
            score['matches_reference'] = (score['eligible'] and
                score['separation']>=reference_score['separation'] and
                score['flat_axis_fraction']<=reference_score['flat_axis_fraction'])
            record = dict(id=method['id']+'_'+scene,scene=scene,method=method,series=series,score=score)
            results.append(record)
            row = dict(scene=scene,**method,**{k:v for k,v in score.items() if k!='metrics'})
            for s,m in enumerate(score['metrics']):
                for k,v in m.items():row['a{}_{}'.format(s,k)]=v
            rows.append(row)
    candidates = []
    for scene in SCENES:
        ranked = sorted([r for r in results if r['scene']==scene and r['score']['eligible']],
                        key=lambda r:r['score']['separation'],reverse=True)
        selected = ranked[:4]
        # Always include the best of each mathematical family, even when poor.
        for name in ('mean','quantile','tail','max','trim10'):
            best = next((r for r in ranked if family(r['method'])==name),None)
            if best and best not in selected:selected.append(best)
        for r in ranked:
            if len(selected)>=8:break
            if r not in selected:selected.append(r)
        for i,r in enumerate(selected):
            r['display_id'] = ('C' if scene=='circle' else 'S')+'{:02d}'.format(i+1)
        candidates.extend(selected)
    output.mkdir(parents=True)
    write_csv(output/'全量搜索结果.csv',rows)
    (output/'搜索空间.json').write_text(json.dumps(dict(methods=methods,scenes=SCENES,
        ranking='min(RSD_VTDF,RSD_RTVTDF)/max(RSD_Naive,RSD_TKAN)',
        eligible='all curves >=12 points and >=90s span; flat curves RSD>=0.1ms; both wavy curves RSD>=10ms',
        reference=reference_score),ensure_ascii=False,allow_nan=False,indent=2)+'\n')
    (output/'绘图数据.json').write_text(json.dumps(dict(figures=candidates,provenance=provenance,
        reference=reference_score),ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n')
    points = [dict(scene=r['scene'],candidate=r['display_id'],method=r['method']['id'],
        strategy=s['strategy'],time_s=x,rtt_stat_ms=y,n=n,run_n=rn)
        for r in candidates for s in r['series'] for x,y,n,rn in zip(s['x'],s['y'],s['n'],s['run_n'])]
    write_csv(output/'候选逐点数据.csv',points)
    shutil.copyfile(Path(__file__).with_name('rtt_shape_search_plot.py'),output/'作图.py')
    write_markdown(output,candidates,rows,reference_score)
    for scene in SCENES:
        ranked = sorted([r for r in results if r['scene']==scene and r['score']['eligible']],
                        key=lambda r:r['score']['separation'],reverse=True)
        print(scene,'searched',len([r for r in results if r['scene']==scene]),
              'eligible',len(ranked),'reference matches',sum(r['score']['matches_reference'] for r in ranked),flush=True)
        for r in ranked[:8]:
            print(r['method']['id'],method_title(r['method']),round(r['score']['separation'],3),
                  [round(m['residual_sd_ms'],2) for m in r['score']['metrics']],flush=True)


def write_markdown(output,candidates,rows,reference):
    intro = '''# 圆圈、蜘蛛网RTT形态口径搜索

目标：参考方阵V00/M25中Naive NDN与TKAN-PDF接近直线、VTDF与RTVTDF起伏明显的形态。仅复用圆圈、蜘蛛网现有请求；方阵不重新搜索、不画新图。

[圆圈候选](圆圈.md) · [蜘蛛网候选](蜘蛛网.md) · [方法与搜索结果](方法与结果.md) · [全部1248项结果](全量搜索结果.csv)

建议先看[圆圈C01：8秒P99](圆圈.md#C01)，以及[蜘蛛网S03：6秒最大值](蜘蛛网.md#S03)。蜘蛛网[S01：10秒最大值](蜘蛛网.md#S01)更平直、点数更少，[S04：4秒最大值](蜘蛛网.md#S04)保留更多起伏点。圆圈目前只找到较接近的形态，分离程度仍弱于方阵。P99与最大值均为尾部RTT统计，不是平均RTT。

本次比较每场景624个固定口径，按明确的波动指标挑选候选供目视比较，属于按外观目标进行的探索，不能作为事先规定的性能检验。所有算法使用同一口径、同一参数；没有算法专属偏移、删峰、限幅或平滑。最大值、上尾均值、分位数均按其真实含义标注。候选保留每类方法的最好结果，即使仍不理想。

重画全部PNG：`python3.8 作图.py`。单图示例：`python3.8 作图.py --candidate C01`。脚本只读本目录JSON，不启动实验，仅输出PNG，可加`--dpi 300`。

'''
    (output/'README.md').write_text(intro)
    details = '# 搜索定义与结果\n\n'
    details += ('方阵原M25的去线性趋势波动标准差（Naive/VTDF/RTVTDF/TKAN）为'+
        ' / '.join('{:.2f}'.format(m['residual_sd_ms']) for m in reference['metrics'])+
        'ms，分离比{:.2f}。只读取这个既有参照，没有搜索或重画方阵。\n\n'.format(reference['separation']))
    for scene in SCENES:
        text = '# {}：RTT形态候选\n\n[返回入口](README.md) · [完整统计方法](方法与结果.md)\n\n'.format(LABELS[scene])
        text += '波动列顺序为Naive NDN / VTDF / RTVTDF / TKAN-PDF；数字越小表示越接近一条直线，单位ms。分离比越大，越接近目标形态。按外观目标挑选，仅作探索；具体比较需看图片与绝对刻度。\n\n'
        choices = [r for r in candidates if r['scene']==scene]
        total = [r for r in rows if r['scene']==scene]
        matched = sum(r['matches_reference'] for r in total)
        details += '## {}\n\n'.format(LABELS[scene])
        details += '624种口径中{}种通过基本点数、时间跨度及非恒值检查，{}种达到方阵参照的分离比和相对平直程度。\n\n'.format(sum(r['eligible'] for r in total),matched)
        best = max((r for r in total if r['eligible']),key=lambda r:r['separation'])
        details += ('最好分离比{:.2f}（方阵{:.2f}）；平直两线的最大残差标准差/图中最大值为{:.3f}%（方阵{:.3f}%）。'
                    '严格同时达到两个参照数值与目视接近目标是不同判断，请结合候选图查看。\n\n').format(
                        best['separation'],reference['separation'],100*best['flat_axis_fraction'],100*reference['flat_axis_fraction'])
        table = '|候选|口径|波动标准差：Naive / VTDF / RTVTDF / TKAN|分离比|\n|---|---|---|---|\n'
        for r in choices:
            stds = ' / '.join('{:.2f}'.format(m['residual_sd_ms']) for m in r['score']['metrics'])
            table += '|[{}]({}.md#{})|{}|{}|{:.2f}|\n'.format(r['display_id'],LABELS[scene],r['display_id'],method_title(r['method']),stds,r['score']['separation'])
            text += '<a id="{}"></a>\n\n## {}：{}\n\n'.format(r['display_id'],r['display_id'],method_title(r['method']))
            text += '搜索编号{}；波动{}ms；分离比{:.2f}。\n\n'.format(r['method']['id'],stds,r['score']['separation'])
            text += '![{}](png/{}.png)\n\n'.format(r['display_id'],r['display_id'])
        (output/(LABELS[scene]+'.md')).write_text(text)
        details += table+'\n'
    details += '''## 口径与权重

每场景624种固定组合：3种请求集合（各自成功DATA、四算法共同成功DATA、全部请求终态）×16种分组（生成时刻1/2/3/4/5/6/8/10秒箱，或时间排序/车辆拼接后每20/40/80/160条）×13种统计（均值、P50/75/90/95/97.5/99、最大值、最高20/10/5/1%样本均值、两端各去10%后的均值）。全部结果写入CSV，未隐藏不符合目标的口径。候选首先包含分离比最高4个，再补足各统计类型的最佳值及后续排名；不为各算法单独挑口径。

生成窗口[20,140)秒；时间箱左闭右开、横轴箱中心；固定条数组按生成时间/种子/节点/序号，车辆拼接按种子/节点/生成时间/序号，分组后按组平均生成时间排序；保留尾组。分位数用线性插值；上尾均值取最大的ceil(n×百分比)条求算术均值，至少1条；去两端均值每端去floor(n×10%)条。不以算法名称决定取舍。

每个统计直接作用于原始请求耗时，而非对聚合点再次改值。Spider合并五种子请求，按请求权重；Circle单种子。共同成功按同场景/种子/request_id配对，核对四策略生成计划一致，只取均成功请求；这会排除困难请求，不能代表总体交付。成功RTT仅取DATA真实(end-send)/1e6；全部请求终态耗时包含TIMEOUT的真实3000ms等待，图轴明确为Terminal wait，不能当成功RTT。上尾均值仅表示尾部，不是总体平均RTT。

## 形态量化

先对各曲线拟合y=a×x+b，以残差的总体标准差RSD衡量相对直线的波动；原始绘图值不做去趋势。分离比=min(RSD_VTDF,RSD_RTVTDF)/max(RSD_Naive,RSD_TKAN)，要求两条起伏曲线同时比两条平直曲线更波动。全量CSV另给原始标准差、最小/最大、相邻有效点平均变化及点数。不跨空箱计算相邻变化。

基本候选须四算法均≥12个有效点且横轴跨度≥90秒，Naive/TKAN的RSD各≥0.1ms（排除超时分位数等退化恒值线），VTDF/RTVTDF的RSD均≥10ms。达到方阵参照还要求分离比不低于原方阵M25，且平直两线最大RSD/图中最大值不高于方阵参照。该判据只辅助目视比较，不是协议性能或显著性判据。所有方法均保留同图共享刻度、从0起、无裁峰值；不同图上限随真实最大值变化，选图请核对刻度。

## 来源与复现

沿用旧图集的Circle baseline23001与Spider16.5dBm baseline93001～93005，共24轮、144000请求、51334成功；来源路径、种子、CSV/manifest SHA256在绘图数据.json中，读取时验证；每轮6000生成与终态闭合、请求身份、生成计划和时延边界均检查。方阵仅读取既有M25参照数值，不读取其原始请求、不生成方阵图片。本次没有仿真、模型训练或推理。

数据与脚本可独立重画候选。完整搜索入口为项目tools/experiments/rtt_shape_search.py，搜索空间.json保存所有参数与参照指标，CSV保留全量结果。候选逐点CSV保存n和run_n；同一集合下不同统计的n表示统计输入总数，上尾均值实际使用ceil(n×百分比)，不是把n条都求均值。
'''
    (output/'方法与结果.md').write_text(details)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args = parser.parse_args()
    search(args.output.resolve())


if __name__=='__main__':
    main()
