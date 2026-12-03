#!/usr/bin/env python3
"""Replot the M25 refinement package from local JSON, output PNG only."""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import MaxNLocator
import numpy as np

COLORS = ('#808080', '#E69F00', '#009E73', '#8E5AA9')
LINES = ('-', '--', '-.', ':')
MARKERS = ('o', 's', '^', 'D')
ALGORITHMS = ('Naive NDN', 'VTDF', 'RTVTDF', 'TKAN-PDF')
SCENES = dict(circle='Circle', grid='Grid', spidermap='Spider')


def draw(record):
    plt.rcParams.update({'font.family': 'serif', 'font.serif': ['Liberation Serif'],
                         'font.size': 11, 'axes.linewidth': .7,
                         'xtick.direction': 'in', 'ytick.direction': 'in'})
    method = record['method']
    fig = plt.figure(figsize=(8, 6.9))
    ax = fig.add_subplot(111, projection='3d')
    for s in record['series']:
        i = s['strategy']; values = [np.nan if v is None else v for v in s['y']]
        ax.plot(s['x'], [i] * len(values), values, color=COLORS[i], linestyle=LINES[i],
                marker=MARKERS[i], markersize=2.7, linewidth=1.1)
    ax.set_xlabel('Interest generation time (s)', labelpad=9)
    ax.set_xlim(20, 140); ax.set_xticks((20, 50, 80, 110, 140))
    ax.set_ylim(-.2, 3.2); ax.set_yticks(range(4)); ax.set_yticklabels(ALGORITHMS, fontsize=8)
    values = [v for s in record['series'] for v in s['y'] if v is not None]
    if method['category'] == 'deviation':
        low, high = min(values), max(values); padding = max(high-low, 1) * .08
        ax.set_zlim(low-padding, high+padding)
        zlabel = 'RTT deviation (ms)'
    else:
        ax.set_zlim(0, max(1.,max(values)*1.08))
        zlabel = 'Smoothed RTT (ms)' if method['kind']=='rolling_median' else 'Mean RTT (ms)'
    ax.zaxis.set_major_locator(MaxNLocator(nbins=5)); ax.tick_params(axis='z', labelsize=8)
    ax.text2D(1.18,.52,zlabel,transform=ax.transAxes,rotation=90,ha='center',va='center',fontsize=10)
    ax.view_init(elev=27,azim=-58); ax.set_box_aspect((1.25,1.,.9))
    processed = method['category'] in ('processed','deviation')
    title = 'M25 — PROCESSED DISPLAY' if processed else 'M25 — aggregation comparison'
    fig.text(.5,.985,title,ha='center',va='top',fontsize=12,fontweight='bold',
             color='#9B2226' if processed else 'black')
    fig.text(.5,.945,method['note'],ha='center',va='top',fontsize=8.5)
    handles=[Line2D([],[],color=COLORS[i],linestyle=LINES[i],marker=MARKERS[i],
                    markersize=3.5,linewidth=1.25,label=ALGORITHMS[i]) for i in range(4)]
    fig.legend(handles=handles,loc='upper center',ncol=4,bbox_to_anchor=(.5,.91),
               frameon=True,fancybox=False,edgecolor='black',framealpha=1)
    ax.text2D(.5,-.12,method['id']+' | '+SCENES[record['scene']],transform=ax.transAxes,
              ha='center',fontsize=11)
    ax.text2D(.5,-.18,'Source successes: '+' / '.join(str(s['selected']) for s in record['series']),
              transform=ax.transAxes,ha='center',fontsize=8)
    fig.subplots_adjust(left=.025,right=.84,bottom=.17,top=.80)
    return fig


def render(folder, variant=None, scene=None, dpi=200):
    payload=json.loads((folder/'绘图数据.json').read_text(encoding='utf-8'))
    chosen=[r for r in payload['figures'] if (variant is None or r['method']['id']==variant)
            and (scene is None or r['scene']==scene)]
    if not chosen:raise ValueError('No matching figure')
    output=folder/'png';output.mkdir(exist_ok=True)
    for r in chosen:
        fig=draw(r);target=output/(r['id']+'.png');temporary=output/('.'+r['id']+'.pending.png')
        try:
            fig.savefig(temporary,format='png',dpi=dpi,bbox_inches='tight',pad_inches=.12)
            temporary.replace(target)
        finally:
            plt.close(fig)
            if temporary.exists():temporary.unlink()
        print(r['id'],flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--variant');parser.add_argument('--scene',choices=tuple(SCENES))
    parser.add_argument('--dpi',type=int,default=200);args=parser.parse_args()
    if args.dpi<50:parser.error('dpi must be at least 50')
    render(Path(__file__).resolve().parent,args.variant,args.scene,args.dpi)


if __name__=='__main__':
    main()
