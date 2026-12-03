#!/usr/bin/env python3
"""Render saved RTT-gallery values; creates PNG files only, never runs simulation."""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import MaxNLocator
import numpy as np


ALGORITHMS = ('Naive NDN', 'VTDF', 'RTVTDF', 'TKAN-PDF')
COLORS = ('#808080', '#E69F00', '#009E73', '#8E5AA9')
LINES = ('-', '--', '-.', ':')
MARKERS = ('o', 's', '^', 'D')
SCENES = dict(circle='Circle', grid='Grid', spidermap='Spider')


def draw(record):
    plt.rcParams.update({'font.family': 'serif', 'font.serif': ['Liberation Serif'],
                         'font.size': 11, 'axes.linewidth': .7,
                         'xtick.direction': 'in', 'ytick.direction': 'in'})
    fig = plt.figure(figsize=(8, 6.4))
    ax = fig.add_subplot(111, projection='3d')
    method = record['method']
    label = ('Within-bin SD (ms)' if method['statistic'] == 'std' else
             'Terminal wait (ms)' if method['cohort'] in ('all', 'handover_all') else
             'Successful RTT (ms)')
    for series in record['series']:
        strategy = series['strategy']
        y = [np.nan if v is None else v for v in series['y']]
        ax.plot(series['x'], [strategy] * len(y), y, color=COLORS[strategy],
                linestyle=LINES[strategy], marker=MARKERS[strategy],
                markersize=2.7, linewidth=1.1)
    ax.set_xlabel('Interest generation time (s)', labelpad=9)
    ax.set_xlim(20, 140)
    ax.set_xticks((20, 50, 80, 110, 140))
    ax.set_ylim(-.2, 3.2)
    ax.set_yticks(range(4))
    ax.set_yticklabels(ALGORITHMS, fontsize=8)
    values = [v for s in record['series'] for v in s['y'] if v is not None]
    high = max(1., max(values) * 1.08) if values else 1.
    ax.set_zlim(0, high)
    ax.zaxis.set_major_locator(MaxNLocator(nbins=5))
    ax.tick_params(axis='z', labelsize=8)
    ax.text2D(1.18, .52, label, transform=ax.transAxes, rotation=90,
              ha='center', va='center', fontsize=10)
    ax.view_init(elev=27, azim=-58)
    ax.set_box_aspect((1.25, 1., .9))
    handles = [Line2D([], [], color=COLORS[i], linestyle=LINES[i], marker=MARKERS[i],
                      markersize=3.5, linewidth=1.25, label=ALGORITHMS[i]) for i in range(4)]
    fig.legend(handles=handles, loc='upper center', ncol=4, bbox_to_anchor=(.5,.99),
               frameon=True, fancybox=False, edgecolor='black', framealpha=1)
    statistic_label = method['statistic'].upper()
    group = '{} s'.format(method['width']) if method['grouping'] == 'time' else '{} records'.format(method['width'])
    subtitle = '{} | {} | {} | {}'.format(method['id'], SCENES[record['scene']], statistic_label, group)
    ax.text2D(.5, -.12, subtitle, transform=ax.transAxes, ha='center', fontsize=11)
    counts = 'Samples: ' + ' / '.join(str(s['selected']) for s in record['series'])
    ax.text2D(.5, -.18, counts, transform=ax.transAxes, ha='center', fontsize=8)
    if not values:
        ax.text2D(.5, .5, 'No eligible requests', transform=ax.transAxes, ha='center')
    fig.subplots_adjust(left=.025, right=.84, bottom=.17, top=.86)
    return fig


def render(folder, method=None, scene=None, dpi=200):
    payload = json.loads((folder / '绘图数据.json').read_text(encoding='utf-8'))
    chosen = [r for r in payload['figures'] if (method is None or r['method']['id'] == method)
              and (scene is None or r['scene'] == scene)]
    if not chosen:
        raise ValueError('No matching figure')
    output = folder / 'png'
    output.mkdir(exist_ok=True)
    for record in chosen:
        fig = draw(record)
        target = output / (record['id'] + '.png')
        temporary = output / ('.' + record['id'] + '.pending.png')
        try:
            fig.savefig(temporary, format='png', dpi=dpi, bbox_inches='tight', pad_inches=.12)
            temporary.replace(target)
        finally:
            plt.close(fig)
            if temporary.exists():
                temporary.unlink()
        print(record['id'], flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--method', help='Method ID, for example M01')
    parser.add_argument('--scene', choices=tuple(SCENES))
    parser.add_argument('--dpi', type=int, default=200)
    args = parser.parse_args()
    if args.dpi < 50:
        parser.error('dpi must be at least 50')
    render(Path(__file__).resolve().parent, args.method, args.scene, args.dpi)


if __name__ == '__main__':
    main()
