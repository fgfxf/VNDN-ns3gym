#!/usr/bin/env python3.8
# -*- coding: utf-8 -*-
"""Grid ISR development candidates. Embedded actual two-seed means/SD.
TKAN-PDF: hello80 ms. Other algorithms: original hello20 ms.
Dashed line: original TKAN-PDF hello20 ms. Only writes two local PNG files.
"""
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

DATA = [{'label': '消费者数量', 'xlabels': [5, 10, 15, 20], 'source_xlabels': [5, 10, 15, 20], 'xlabel': 'Number of consumers (vehicles)', 'conditions': ['n5-v30-k3000', 'baseline', 'n15-v30-k9000', 'n20-v30-k12000'], 'filename': '01_消费者数量_兴趣满足率', 'series': [{'strategy': 0, 'points': [{'estimate': 71.58333333333334, 'run_sd': 7.51890210661696}, {'estimate': 64.17500000000001, 'run_sd': 1.7324116139070433}, {'estimate': 58.12777777777778, 'run_sd': 0.9820927516479855}, {'estimate': 52.212500000000006, 'run_sd': 2.4454109516034785}]}, {'strategy': 1, 'points': [{'estimate': 86.33333333333334, 'run_sd': 0.565685424949236}, {'estimate': 85.88333333333333, 'run_sd': 2.309882151876055}, {'estimate': 83.48888888888888, 'run_sd': 0.9899494936611605}, {'estimate': 79.41666666666666, 'run_sd': 0.011785113019775122}]}, {'strategy': 2, 'points': [{'estimate': 92.15, 'run_sd': 0.6363961030678867}, {'estimate': 91.775, 'run_sd': 0.7424621202458729}, {'estimate': 89.57777777777778, 'run_sd': 1.5870618866631467}, {'estimate': 87.82916666666667, 'run_sd': 0.5480077554195784}]}, {'strategy': 3, 'points': [{'estimate': 92.81666666666666, 'run_sd': 0.11785113019776126}, {'estimate': 90.99166666666667, 'run_sd': 0.8367430244040739}, {'estimate': 90.27777777777777, 'run_sd': 0.7856742013183783}, {'estimate': 89.0625, 'run_sd': 0.606933320518444}]}], 'original_tkan': [{'estimate': 92.06666666666666, 'run_sd': 0.5185449728701356}, {'estimate': 89.88333333333333, 'run_sd': 1.6499158227686075}, {'estimate': 87.98333333333333, 'run_sd': 1.1706545599644025}, {'estimate': 85.875, 'run_sd': 0.7660323462854332}]}, {'label': '请求速率', 'xlabels': [12, 25, 50, 75, 100], 'source_xlabels': [12.5, 25.0, 50.0, 75.0, 100.0], 'xlabel': 'Request rate (interests/s)', 'conditions': ['n10-v30-k1500', 'n10-v30-k3000', 'baseline', 'n10-v30-k9000', 'n10-v30-k12000'], 'filename': '02_请求速率_兴趣满足率', 'series': [{'strategy': 0, 'points': [{'estimate': 67.83333333333334, 'run_sd': 1.2727922061357835}, {'estimate': 68.36666666666667, 'run_sd': 0.37712361663283406}, {'estimate': 64.17500000000001, 'run_sd': 1.7324116139070433}, {'estimate': 65.07222222222222, 'run_sd': 4.549053625633459}, {'estimate': 60.24583333333334, 'run_sd': 5.733457484120918}]}, {'strategy': 1, 'points': [{'estimate': 84.86666666666666, 'run_sd': 2.8284271247461903}, {'estimate': 84.98333333333333, 'run_sd': 3.0405591591021626}, {'estimate': 85.88333333333333, 'run_sd': 2.309882151876055}, {'estimate': 84.43333333333334, 'run_sd': 1.429927046399465}, {'estimate': 80.90416666666667, 'run_sd': 3.235013523928457}]}, {'strategy': 2, 'points': [{'estimate': 91.6, 'run_sd': 0.09428090415821101}, {'estimate': 91.6, 'run_sd': 0.14142135623731153}, {'estimate': 91.775, 'run_sd': 0.7424621202458729}, {'estimate': 89.73333333333333, 'run_sd': 2.7812866726670897}, {'estimate': 86.59583333333333, 'run_sd': 4.8849293466970645}]}, {'strategy': 3, 'points': [{'estimate': 91.1, 'run_sd': 0.6128258770283365}, {'estimate': 91.31666666666666, 'run_sd': 0.3535533905932738}, {'estimate': 90.99166666666667, 'run_sd': 0.8367430244040739}, {'estimate': 88.95555555555555, 'run_sd': 3.849803586460091}, {'estimate': 86.15, 'run_sd': 6.399316369738253}]}], 'original_tkan': [{'estimate': 92.1, 'run_sd': 0.04714045207911054}, {'estimate': 91.71666666666667, 'run_sd': 0.07071067811865074}, {'estimate': 89.88333333333333, 'run_sd': 1.6499158227686075}, {'estimate': 87.03888888888889, 'run_sd': 4.65904801381803}, {'estimate': 83.25416666666666, 'run_sd': 7.31266262877088}]}]


def draw(record):
    plt.rcParams.update({"font.family":"serif", "font.serif":["Liberation Serif"],
                         "font.size":11, "xtick.direction":"in", "ytick.direction":"in"})
    fig, ax = plt.subplots(figsize=(7.8, 4.8))
    colors=("#808080", "#E69F00", "#009E73", "#8E5AA9")
    names=("Naive NDN (20 ms)", "VTDF (20 ms)", "RTVTDF (20 ms)", "TKAN-PDF (80 ms)")
    x=np.arange(len(record["xlabels"]));width=.19
    for series in record["series"]:
        i=series["strategy"];points=series["points"]
        ax.bar(x+(i-1.5)*width,[p["estimate"] for p in points],width=width*.94,
               yerr=[p["run_sd"] for p in points],color=colors[i],edgecolor="black",
               linewidth=.5,error_kw=dict(elinewidth=.7,capsize=2),label=names[i])
    ax.plot(x+1.5*width,[p["estimate"] for p in record["original_tkan"]],
            linestyle="--",marker="o",markersize=3,color="#50286B",linewidth=1,
            label="TKAN-PDF original (20 ms)")
    ax.set_xticks(x);ax.set_xticklabels(record["xlabels"])
    ax.set_xlabel(record["xlabel"]);ax.set_ylabel("Interest satisfaction ratio (%)")
    ax.set_ylim(0,100);ax.set_title("Grid: development comparison")
    ax.tick_params(top=True,right=True)
    ax.legend(loc="lower left",ncol=2,fontsize=8,frameon=True)
    fig.text(.5,.015,"Two original seeds; bars: mean +/- run SD. Configuration comparison.",
             ha="center",fontsize=9)
    fig.tight_layout(rect=(0,.04,1,1))
    return fig


def main():
    for record in DATA:
        fig=draw(record)
        path=Path(__file__).resolve().parent/(record["filename"]+".png")
        fig.savefig(path,dpi=200,bbox_inches="tight");plt.close(fig)
        print(path.name,flush=True)


if __name__=="__main__":
    main()
