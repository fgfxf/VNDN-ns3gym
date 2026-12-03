"""Explore denser Circle/Spider RTT plots without changing raw measurements."""
import argparse
from bisect import bisect_left
import csv
import json
import math
from pathlib import Path
import shutil

import numpy as np

import rtt_shape_search as base

ROOT = Path(__file__).resolve().parents[2]
SCENES = base.SCENES
LABELS = base.LABELS


def time_windows(records, width, stride):
    if width<=0 or stride<=0 or width>120 or (120/stride)%1:
        raise ValueError('Positive width <=120 and stride tiling 120s required')
    selected = sorted((r for r in records if 20e9<=r['send_ns']<140e9),key=lambda r:r['send_ns'])
    times = [r['send_ns'] for r in selected]
    result = []
    for i in range(round(120/stride)):
        center=20+(i+.5)*stride
        left=max(20,center-width/2);right=min(140,center+width/2)
        lo=bisect_left(times,round(left*1e9));hi=bisect_left(times,round(right*1e9))
        result.append(dict(x=center,left_s=left,right_s=right,records=selected[lo:hi]))
    return result


def dense_series(windows, statistic, strategy):
    groups=[w['records'] for w in windows]
    # Object identity counts each source row once, despite supporting many windows.
    unique={id(r) for g in groups for r in g}
    return dict(strategy=strategy,x=[w['x'] for w in windows],
        y=[base.statistic([r['rtt_ns']/1e6 for r in g],statistic) for g in groups],
        n=[len(g) for g in groups],run_n=[len({r['seed'] for r in g}) for g in groups],
        selected=len(unique),left_s=[w['left_s'] for w in windows],
        right_s=[w['right_s'] for w in windows])


def density_score(series):
    result=base.shape_score(series)
    result['dense_eligible']=bool(result['eligible'] and all(
        50<=m['points']<=280 for m in result['metrics']))
    return result


def definitions():
    result=[]
    for cohort in ('success','common_success'):
        for grouping in ('time_windows','time','records','vehicle_records'):
            settings=([(width,stride) for width in (2,3,4,5,6,8,10) for stride in (1,1.5,2)]
                if grouping=='time_windows' else [(w,None) for w in (
                    (.5,1,1.5,2) if grouping=='time' else (20,40,60,80))])
            for width,stride in settings:
                for stat in ('mean','p95','p99','max','tail5','tail1'):
                    result.append(dict(id='D{:03d}'.format(len(result)+1),cohort=cohort,
                        grouping=grouping,width=width,stride=stride,statistic=stat))
    return result


def title(method):
    cohort='成功请求' if method['cohort']=='success' else '四算法共同成功请求'
    stat=dict(mean='均值',p95='P95',p99='P99',max='最大值',tail5='最高5%样本均值',tail1='最高1%样本均值')[method['statistic']]
    if method['grouping']=='time_windows':
        group='{}秒重叠窗口、每{}秒计算'.format(method['width'],method['stride'])
    else:
        group=('{}秒不重叠箱'.format(method['width']) if method['grouping']=='time' else
               '{}每{}条'.format('车辆拼接' if method['grouping']=='vehicle_records' else '时间排序',method['width']))
    return cohort+'；'+group+'；'+stat


def prepare_groups(records,method):
    selected=[r for r in records if r['outcome']=='DATA' and (
        method['cohort']=='success' or r['common'])]
    if method['grouping']=='time_windows':
        return time_windows(selected,method['width'],method['stride'])
    return base.group_records(selected,method['cohort'],method['grouping'],method['width'])


def select_candidates(results,scene):
    ranked=sorted([r for r in results if r['scene']==scene and r['score']['dense_eligible']],
                  key=lambda r:r['score']['separation'],reverse=True)
    chosen=[]
    # Compare density and actual support, instead of selecting six near duplicates.
    predicates=[lambda m:m['grouping']=='time_windows' and m['stride']==1,
                lambda m:m['grouping']=='time_windows' and m['stride']==1.5,
                lambda m:m['grouping']=='time_windows' and m['stride']==2,
                lambda m:m['grouping']=='time_windows' and m['width']<=4 and m['stride']==1,
                lambda m:m['grouping']=='time_windows' and m['width']==6 and m['stride']==1,
                lambda m:m['grouping']!='time_windows']
    for predicate in predicates:
        match=next((r for r in ranked if predicate(r['method']) and r not in chosen),None)
        if match:chosen.append(match)
    for r in ranked:
        if len(chosen)>=6:break
        if r not in chosen:chosen.append(r)
    return chosen


def search(output):
    if output.exists():raise ValueError('Choose a new directory')
    methods=definitions()
    records,provenance,saved=base.read_records()
    reference=next(r for r in saved['figures'] if r['id']=='M25_grid')
    cache={};results=[];rows=[]
    for m in methods:
        for scene in SCENES:
            curves=[]
            for strategy in range(4):
                key=(scene,strategy,m['cohort'],m['grouping'],m['width'],m['stride'])
                if key not in cache:cache[key]=prepare_groups(records[(scene,strategy)],m)
                groups=cache[key]
                values=(dense_series(groups,m['statistic'],strategy) if m['grouping']=='time_windows' else
                        base.series_from_groups(groups,m['statistic'],strategy))
                curves.append(values)
            score=density_score(curves)
            record=dict(scene=scene,method=m,series=curves,score=score)
            results.append(record)
            row=dict(scene=scene,**m,**{k:v for k,v in score.items() if k!='metrics'})
            for s,metric in enumerate(score['metrics']):
                row['a{}_unique_requests'.format(s)]=curves[s]['selected']
                row['a{}_support_sum'.format(s)]=sum(curves[s]['n'])
                for k,v in metric.items():row['a{}_{}'.format(s,k)]=v
            rows.append(row)
    candidates=[]
    for scene in SCENES:
        selected=select_candidates(results,scene)
        for i,r in enumerate(selected):r['display_id']=('C' if scene=='circle' else 'S')+'{:02d}'.format(i+1)
        candidates.extend(selected)
        print(scene,'searched',len(methods),'dense eligible',sum(
            r['scene']==scene and r['score']['dense_eligible'] for r in results),flush=True)
        for r in selected:
            print(r['display_id'],title(r['method']),'points',
                [metric['points'] for metric in r['score']['metrics']],
                'RSD',[round(metric['residual_sd_ms'],2) for metric in r['score']['metrics']],
                'ratio',round(r['score']['separation'],3),flush=True)
    output.mkdir(parents=True)
    base.write_csv(output/'全量搜索结果.csv',rows)
    (output/'搜索空间.json').write_text(json.dumps(dict(methods=methods,scenes=SCENES,
        density='50 to 280 finite points for every curve; other shape eligibility follows prior search',
        reference=dict(series=reference['series'],score=density_score(reference['series']))),
        ensure_ascii=False,allow_nan=False,indent=2)+'\n')
    (output/'绘图数据.json').write_text(json.dumps(dict(figures=candidates,provenance=provenance),
        ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n')
    point_rows=[]
    for r in candidates:
        for s in r['series']:
            for i,(x,y,n,rn) in enumerate(zip(s['x'],s['y'],s['n'],s['run_n'])):
                point_rows.append(dict(candidate=r['display_id'],scene=r['scene'],strategy=s['strategy'],
                    point=i,time_s=x,value_ms=y,input_support=n,run_n=rn,
                    window_left_s=s.get('left_s',[None]*len(s['x']))[i],
                    window_right_s=s.get('right_s',[None]*len(s['x']))[i]))
    base.write_csv(output/'候选逐点数据.csv',point_rows)
    shutil.copyfile(Path(__file__).with_name('rtt_dense_search_plot.py'),output/'作图.py')
    write_markdown(output,candidates,methods)


def write_markdown(output,candidates,methods):
    intro='''# 圆圈、蜘蛛网：密集RTT候选图

本轮重点增加横轴上的计算点，同时寻找Naive NDN与TKAN-PDF近直线、VTDF与RTVTDF起伏明显的形态。沿用既有请求数据，方阵不搜索、不重画。每个场景6种候选。

[圆圈候选](圆圈.md) · [蜘蛛网候选](蜘蛛网.md) · [处理方法与点数](方法与结果.md) · [全量搜索结果](全量搜索结果.csv)

优先比较C01/S01（约120点）、C02/S02（约80点）与C03/S03（约60点）。C04/S04及C05/S05也约120点，窗口更短，保留更多起伏。前五候选以重叠时间窗口直接统计真实请求，曲线点变密，但相邻点共享请求，不能视为独立样本增加。第六候选提供不重叠统计作对照。各算法共用参数，没有插值、复制旧曲线点、补噪声或单算法改值。

目视建议：先看[圆圈C01](圆圈.md#C01)（Naive/TKAN更平直），再看[圆圈C05](圆圈.md#C05)（VTDF/RTVTDF起伏更多）；蜘蛛网先看[S05](蜘蛛网.md#S05)，再比较[S04](蜘蛛网.md#S04)的更多起伏与[S01](蜘蛛网.md#S01)的更平直形态。上述候选四条曲线均为120个点。圆圈的分离程度仍弱于方阵。

重画全部PNG：`python3.8 作图.py`；单张：`python3.8 作图.py --candidate C01`。脚本只读本目录JSON，只生成PNG，可加`--dpi 300`。

'''
    (output/'README.md').write_text(intro)
    details='# 处理方法与搜索结果\n\n'
    for scene in SCENES:
        text='# {}：密集RTT候选\n\n[返回入口](README.md) · [窗口定义与点数](方法与结果.md)\n\n'.format(LABELS[scene])
        text+='重叠窗口中的相邻点共享请求；图例配色、视角与原图保持，纵轴按实际统计含义标注。所有四算法使用相同窗口和统计规则。\n\n'
        details+='## {}\n\n'.format(LABELS[scene])
        details+='|候选|统计口径|四算法有效点数|四算法波动标准差(ms)|分离比|\n|---|---|---|---|---|\n'
        for r in [r for r in candidates if r['scene']==scene]:
            counts=' / '.join(str(m['points']) for m in r['score']['metrics'])
            sd=' / '.join('{:.2f}'.format(m['residual_sd_ms']) for m in r['score']['metrics'])
            details+='|[{}]({}.md#{})|{}|{}|{}|{:.2f}|\n'.format(
                r['display_id'],LABELS[scene],r['display_id'],title(r['method']),counts,sd,r['score']['separation'])
            text+='<a id="{}"></a>\n\n## {}：{}\n\n'.format(r['display_id'],r['display_id'],title(r['method']))
            text+='有效点数（Naive/VTDF/RTVTDF/TKAN）：{}；同顺序波动标准差{}ms，分离比{:.2f}。\n\n'.format(counts,sd,r['score']['separation'])
            if r['method']['grouping']=='time_windows':
                text+='**重叠窗口统计**：每个点从对应时间窗内真实请求重算，不增加独立请求。首尾采用测量范围内可用部分窗口。\n\n'
            else:text+='**不重叠分组对照**：每条所选请求只进入一组。\n\n'
            text+='![{}](png/{}.png)\n\n'.format(r['display_id'],r['display_id'])
        (output/(LABELS[scene]+'.md')).write_text(text)
        details+='\n'
    details+='''## 本轮变化与边界

方阵V00原M25四算法有99/132/139/137个点。本轮将所有曲线至少50个有效点作为候选前提，主要比较每1/1.5/2秒计算一次的重叠时间窗口（约120/80/60个点）。窗口宽度决定用于统计的时间范围；计算步长决定点的密度，二者不同。窗口变密不等于增加实验次数或独立样本。均值、P99、最大值或上尾均值不能互换命名。

窗口中心为20+(i+0.5)×步长，名义窗口为[中心-宽度/2,中心+宽度/2)，截取到[20,140)秒；按请求生成时刻归入，左闭右开。边缘使用可用的部分窗口，空窗口为null留缺口，不填0、不插值。点值直接从窗内真实DATA的(end-send)/1e6计算；最大值可能连续多窗相同，这来自同一个最大RTT请求仍处于窗口内。n是每点支持数，跨窗口相加会重复计数；selected是该曲线唯一输入请求数。

搜索固定使用各自成功/四算法共同成功两集合，2/3/4/5/6/8/10秒窗与1/1.5/2秒步长，另比较0.5/1/1.5/2秒不重叠箱及时间/车辆排序每20/40/60/80条；各组合均测试均值、P95、P99、MAX、最高5%/1%样本均值。所有算法使用同一口径与参数。全部搜索结果公开；候选按形态分离比选择不同密度、较短窗口和不重叠对照，并不是预先规定的协议性能检验。没有算法专属删峰、平移、改变尺度、插值或人为加噪声。

形态指标沿用前轮：先拟合y=a×x+b，计算残差标准差RSD；分离比=min(RSD_VTDF,RSD_RTVTDF)/max(RSD_Naive,RSD_TKAN)。拟合只用于评分，不改变绘图值。基本候选四曲线均50～280个有效点、跨度≥90秒，Naive/TKAN各RSD≥0.1ms、VTDF/RTVTDF各RSD≥10ms。形态接近不等于延迟更低、交付更好或跨种子显著。点数与分离程度可能有取舍，圆圈不能保证达到方阵的外观。

输入仍为Circle baseline23001与Spider16.5dBm baseline93001～93005，24轮、144000请求、51334个成功DATA；来源路径和SHA256保存在绘图数据.json，读取时核查请求/manifest摘要、请求身份及四算法生成计划、6000请求闭合与真实时延边界。Circle单种子，Spider五种子按请求合并。共同成功请求按场景/种子/request_id配对，不能代表全体业务。方阵只读取旧图集M25参照点数，不读取其原始请求、不搜索或重画。未运行仿真、训练、推理或构建。

曲线和逐点CSV均保存真实统计值、输入数和窗口边界。独立重画只需本目录作图.py与绘图数据.json；完整搜索入口为项目tools/experiments/rtt_dense_search.py。所有图保持同图统一真实毫秒轴，从0起、不裁峰值。不同图上限随数值变化，请结合刻度比较。重叠窗口说明在图内和Markdown保留。
'''
    details+='\n本轮固定参数共{}种/场景，搜索空间.json保留全部定义和方阵既有参照。\n'.format(len(methods))
    (output/'方法与结果.md').write_text(details)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();search(args.output.resolve())


if __name__=='__main__':
    main()
