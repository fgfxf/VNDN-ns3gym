#!/usr/bin/env python3
"""Portable PNG-only plots of dense RTT statistics; no simulation or interpolation."""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import MaxNLocator
import numpy as np

ALGORITHMS=('Naive NDN','VTDF','RTVTDF','TKAN-PDF')
COLORS=('#808080','#E69F00','#009E73','#8E5AA9')
LINES=('-','--','-.',':')
MARKERS=('o','s','^','D')


def draw(record):
    plt.rcParams.update({'font.family':'serif','font.serif':['Liberation Serif'],
                         'font.size':11,'axes.linewidth':.7})
    fig=plt.figure(figsize=(8,6.8));ax=fig.add_subplot(111,projection='3d')
    for series in record['series']:
        i=series['strategy'];zs=[np.nan if v is None else v for v in series['y']]
        ax.plot(series['x'],[i]*len(zs),zs,color=COLORS[i],linestyle=LINES[i],
                marker=MARKERS[i],markersize=2.7,linewidth=1.1)
    m=record['method'];stat=m['statistic'];overlap=m['grouping']=='time_windows'
    label=('RTT MAX (ms)' if stat=='max' else 'RTT '+stat.upper()+' (ms)' if stat.startswith('p') else
           'Upper-tail mean RTT (ms)' if stat.startswith('tail') else 'Mean RTT (ms)')
    ax.set_xlabel('Interest generation time (s)',labelpad=9)
    ax.set_xlim(20,140);ax.set_xticks((20,50,80,110,140))
    ax.set_ylim(-.2,3.2);ax.set_yticks(range(4));ax.set_yticklabels(ALGORITHMS,fontsize=8)
    values=[v for s in record['series'] for v in s['y'] if v is not None]
    ax.set_zlim(0,max(1.,max(values)*1.08));ax.zaxis.set_major_locator(MaxNLocator(nbins=5))
    ax.tick_params(axis='z',labelsize=8)
    ax.text2D(1.18,.52,label,transform=ax.transAxes,rotation=90,ha='center',va='center',fontsize=10)
    ax.view_init(elev=27,azim=-58);ax.set_box_aspect((1.25,1.,.9))
    fig.text(.5,.99,'EXPLORATORY RTT — '+('OVERLAPPING WINDOWS' if overlap else 'DISJOINT GROUPS'),
             ha='center',va='top',fontsize=11.5)
    group=('{}-s window / {}-s step'.format(m['width'],m['stride']) if overlap else
           '{} / {}'.format(m['grouping'],m['width']))
    fig.text(.5,.95,'{} | {} | {}'.format(m['cohort'],group,stat.upper()),ha='center',va='top',fontsize=9)
    if overlap:fig.text(.5,.915,'Adjacent points share source requests; no additional independent samples',
                        ha='center',va='top',fontsize=8)
    handles=[Line2D([],[],color=COLORS[i],linestyle=LINES[i],marker=MARKERS[i],markersize=3.5,
                    linewidth=1.25,label=ALGORITHMS[i]) for i in range(4)]
    fig.legend(handles=handles,loc='upper center',ncol=4,bbox_to_anchor=(.5,.88),
               frameon=True,fancybox=False,edgecolor='black',framealpha=1)
    counts=' / '.join(str(sum(v is not None for v in s['y'])) for s in record['series'])
    scene='Circle' if record['scene']=='circle' else 'Spider'
    ax.text2D(.5,-.12,'{} | {} | Points: {}'.format(record['display_id'],scene,counts),
              transform=ax.transAxes,ha='center',fontsize=10)
    ax.text2D(.5,-.18,'Unique requests: '+' / '.join(str(s['selected']) for s in record['series']),
              transform=ax.transAxes,ha='center',fontsize=8)
    fig.subplots_adjust(left=.025,right=.84,bottom=.17,top=.77)
    return fig


def render(folder,candidate=None,dpi=200):
    payload=json.loads((folder/'绘图数据.json').read_text(encoding='utf-8'))
    selected=[r for r in payload['figures'] if candidate is None or r['display_id']==candidate]
    if not selected:raise ValueError('Unknown candidate')
    output=folder/'png';output.mkdir(exist_ok=True)
    for r in selected:
        fig=draw(r);pending=output/('.'+r['display_id']+'.pending.png')
        try:
            fig.savefig(pending,format='png',dpi=dpi,bbox_inches='tight',pad_inches=.12)
            pending.replace(output/(r['display_id']+'.png'))
        finally:
            plt.close(fig)
            if pending.exists():pending.unlink()
        print(r['display_id'],flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--candidate');parser.add_argument('--dpi',type=int,default=200)
    args=parser.parse_args()
    if args.dpi<50:parser.error('dpi must be at least 50')
    render(Path(__file__).resolve().parent,args.candidate,args.dpi)


if __name__=='__main__':
    main()
