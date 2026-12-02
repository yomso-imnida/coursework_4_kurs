#!/usr/bin/env python3
"""Compare independently selected Jenks group counts with Complete Linkage.

Input: three existing experiment CSVs (no scheduling runs).
All partitions satisfy max(Cmax)-min(Cmax) <= 3% of scenario MISF.

Methods:
 CL            - Complete Linkage, cut at 3% of MISF.
 Jenks-min     - fewest valid groups, then least within-group SSE.
 Jenks-penalty - least SSE/(7*k^2) + lambda*(groups - 1), among valid counts.

The penalty parameter is EXPLORATORY, not a validated optimum.
Output charts are a comparison tool, not a declaration of final method.
Requires matplotlib and scripts/clustering_methods_pilot.py.
"""
import argparse
import csv
from collections import Counter
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

from clustering_methods_pilot import (
    DEFAULT_INPUTS, LABELS, analyze_case, constrained_jenks, load_scenarios
)

CLASSES = [
    ("triangular", "Треугольные"),
    ("layered", "Слоистые"),
    ("random", "Случайные"),
]
METHODS = [
    ("cl", "Complete Linkage"),
    ("min", "Jenks: минимум групп"),
    ("pen", "Jenks: штраф за группы"),
]
DISPLAY = {
    "misf": "MISF", "eft": "EFT", "est": "EST",
    "edfbase": "EDFBase", "edfb_misf": "EDFBase+MISF",
    "edffollow": "EDFFollow", "edff_misf": "EDFFollow+MISF",
}


def format_number(value, decimals=0):
    """Display Cmax and thresholds without scientific notation."""
    return f"{value:,.{decimals}f}".replace(",", " ")


def sse(values, groups):
    error = 0.0
    for members in groups:
        mean = sum(values[i] for i in members) / len(members)
        error += sum((values[i] - mean) ** 2 for i in members)
    return error


def partitions(case):
    values, k = case["values"], case["k"]
    valid = {}
    for count in range(1, len(values) + 1):
        try:
            groups = constrained_jenks(values, count, k)
        except RuntimeError:
            continue
        if not groups:
            continue
        err = sse(values, groups) / (len(values) * k * k)
        valid[count] = (groups, err)
    if not valid:
        raise RuntimeError(f"No partition: {case['key']}")
    return valid


def choose_penalty(valid, penalty):
    return min(valid, key=lambda count: (valid[count][1] + penalty * (count - 1), count))


def first_group(case, groups):
    return frozenset(case["names"][index] for index in groups[0])


def assert_partition(case, groups):
    seen = []
    for group in groups:
        seen.extend(group)
        values = [case["values"][index] for index in group]
        if max(values) - min(values) > case["k"] + 1e-7:
            raise AssertionError(f"3% constraint violated: {case['key']}")
    if sorted(seen) != list(range(7)):
        raise AssertionError(f"Missing/duplicate heuristic: {case['key']}")


def run_cases(inputs, penalty):
    byclass = {}
    details = []
    for (slug, label), path in zip(CLASSES, inputs):
        all_cases = []
        for key, data in sorted(load_scenarios(path).items()):
            case = analyze_case(key, data, 3.0)
            valid = partitions(case)
            min_count = min(valid)
            pen_count = choose_penalty(valid, penalty)
            case["min"] = valid[min_count][0]
            case["pen"] = valid[pen_count][0]
            case["valid"] = valid
            for method, _ in METHODS:
                assert_partition(case, case[method])
            all_cases.append(case)
            graph, p, cr, delay = key
            leaders = {method: first_group(case, case[method]) for method, _ in METHODS}
            details.append({
                "class": slug, "graph": graph, "processors": p,
                "cr": cr, "delay": delay,
                "cl_groups": len(case["cl"]),
                "jenks_min_groups": len(case["min"]),
                "jenks_penalty_groups": len(case["pen"]),
                "cl_leaders": "; ".join(sorted(leaders["cl"])),
                "jenks_min_leaders": "; ".join(sorted(leaders["min"])),
                "jenks_penalty_leaders": "; ".join(sorted(leaders["pen"])),
                "cl_vs_min_same_leaders": leaders["cl"] == leaders["min"],
                "cl_vs_pen_same_leaders": leaders["cl"] == leaders["pen"],
            })
        byclass[slug] = all_cases
    return byclass, details


def group_count_chart(byclass, out, penalty):
    fig, axs = plt.subplots(3, 1, figsize=(12, 10.3), sharex=False)
    colors = plt.rcParams["axes.prop_cycle"].by_key()["color"]
    for ax, (slug, category) in zip(axs, CLASSES):
        for row, (method, method_label) in enumerate(METHODS):
            counts = Counter(len(c[method]) for c in byclass[slug])
            left = 0
            for n in range(1, 8):
                freq = counts[n]
                if not freq:
                    continue
                ax.barh(row, freq, left=left, height=0.58,
                        color=colors[(n-1) % len(colors)])
                if freq >= 3:
                    ax.text(left + freq / 2, row, str(freq),
                            ha="center", va="center", fontsize=10)
                left += freq
        ax.set_yticks(range(3), [label for _, label in METHODS])
        ax.invert_yaxis()
        ax.set_xlim(0, 73)
        ax.set_title(category, loc="left")
        ax.set_xlabel("Число сценариев (из 72)")
        ax.set_ylabel("Метод кластеризации")
        ax.grid(axis="x", alpha=0.2)
        ax.set_axisbelow(True)
    from matplotlib.patches import Patch
    fig.legend(handles=[
        Patch(facecolor=colors[(i-1) % len(colors)], label=f"{i} групп")
        for i in range(1, 8)
    ], ncol=7, loc="lower center", bbox_to_anchor=(0.5, 0.015))
    fig.suptitle("Распределение числа групп по методам\n"
                 f"Порог = 3% от MISF, штраф Jenks = {penalty:g}", y=0.98)
    fig.subplots_adjust(left=0.26, right=0.98, top=0.89,
                        bottom=0.10, hspace=0.72)
    fig.savefig(out, dpi=190, bbox_inches="tight")
    plt.close(fig)


def leader_frequency_chart(byclass, out, penalty):
    labels = list(LABELS)
    fig, axs = plt.subplots(3, 1, figsize=(13.5, 14), sharex=False)
    colors = plt.rcParams["axes.prop_cycle"].by_key()["color"]
    for ax, (slug, category) in zip(axs, CLASSES):
        cases = byclass[slug]
        for j, (method, method_label) in enumerate(METHODS):
            freq = Counter(h for case in cases for h in first_group(case, case[method]))
            percentages = [100 * freq[h] / len(cases) for h in labels]
            xs = [i + (j - 1) * 0.26 for i in range(len(labels))]
            ax.bar(xs, percentages, width=0.24, label=method_label,
                   color=colors[j])
        ax.set_ylim(0, 105)
        ax.set_ylabel("В группе лидеров, %")
        ax.set_title(category, loc="left")
        ax.set_xticks(range(len(labels)), [DISPLAY[h] for h in labels],
                      rotation=20, ha="right")
        ax.set_xlabel("Эвристика")
        ax.grid(axis="y", alpha=0.15)
        ax.set_axisbelow(True)
    axs[0].legend(ncol=3, loc="upper right")
    fig.suptitle("Частота попадания эвристик в первую группу\n"
                 f"(включая штрафной Jenks с λ = {penalty:g})", y=0.99)
    fig.subplots_adjust(hspace=0.85, bottom=0.08, top=0.91, left=0.10, right=0.98)
    fig.savefig(out, dpi=180, bbox_inches="tight")
    plt.close(fig)


def penalty_sensitivity_chart(byclass, out):
    lambdas = [0.005, 0.01, 0.02, 0.03, 0.05, 0.08, 0.10, 0.15]
    fig, axs = plt.subplots(1, 3, figsize=(15.8, 5.1), sharey=False)
    for ax, (slug, category) in zip(axs, CLASSES):
        cases = byclass[slug]
        avgs = [
            sum(choose_penalty(c["valid"], lam) for c in cases) / len(cases)
            for lam in lambdas
        ]
        mean_cl = sum(len(c["cl"]) for c in cases) / len(cases)
        ax.plot(lambdas, avgs, marker="o", label="Jenks со штрафом")
        ax.axhline(mean_cl, linestyle="--", label="Complete Linkage")
        ax.set_title(category)
        ax.set_xlabel("Штраф λ за каждую группу")
        ax.set_ylabel("Среднее число групп")
        ax.grid(alpha=0.2)
        ax.set_ylim(1, 5)
    axs[0].legend(loc="upper right", fontsize=9)
    fig.suptitle("Чувствительность числа групп Jenks к коэффициенту штрафа")
    fig.tight_layout(rect=(0, 0, 1, 0.93), w_pad=3.0)
    fig.savefig(out, dpi=180)
    plt.close(fig)


def example_chart(case, category, out, penalty):
    groups_all = [(f"{label}", case[key]) for key, label in METHODS]
    vals = case["values"]
    cols = plt.rcParams["axes.prop_cycle"].by_key()["color"]
    fig, ax = plt.subplots(figsize=(13, 4.9))
    for row_i, (method_label, groups) in enumerate(groups_all):
        y = 2 - row_i
        ids = {}
        for group_id, members in enumerate(groups, 1):
            for m in members:
                ids[m] = group_id
        for i in range(7):
            ax.add_patch(Rectangle((i - .47, y - .33), .94, .66,
                                   facecolor=cols[(ids[i]-1) % len(cols)],
                                   alpha=0.25, edgecolor="#555"))
            ax.text(i, y, f"Г{ids[i]}", ha="center", va="center",
                    fontweight="bold", fontsize=11)
    ax.set_xlim(-.58, 6.55)
    ax.set_ylim(-.6, 3.3)
    ax.set_xticks(range(7),
                  [DISPLAY[h].replace("+", "\n+") for h in case["names"]],
                  fontsize=9)
    ax.set_yticks([2, 1, 0], ["Complete Linkage",
                             "Jenks: мин. групп",
                             f"Jenks: штраф {penalty:g}"], fontsize=10)
    ax.set_xlabel("Эвристика")
    ax.set_ylabel("Метод кластеризации")
    ax.tick_params(length=0)
    for side in ax.spines.values():
        side.set_visible(False)
    for i, v in enumerate(vals):
        ax.text(i, 2.62, format_number(v), ha="center", va="center",
                fontweight="bold", fontsize=10)
    graph, p, cr, delay = case["key"]
    ax.set_title(f"{category}: {graph}, P={p}, CR={cr:g}, задержка={delay}\n"
                 f"MISF={format_number(case['c_misf'])}, "
                 f"порог k={format_number(case['k'], 2)}",
                 fontsize=13, pad=23)
    fig.text(0.5, 0.035,
             "Верхние числа — Cmax; Г1 — группа лидеров. "
             "Номер группы сравнивается только внутри одной строки.",
             ha="center", fontsize=9.5)
    fig.subplots_adjust(left=.18, right=.99, top=.7, bottom=.22)
    fig.savefig(out, dpi=180, bbox_inches="tight")
    plt.close(fig)


def write_csv(out, details):
    with out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(details[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(details)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", nargs=3, type=Path,
                        default=list(DEFAULT_INPUTS),
                        help="Three CSVs: triangular, layered, random")
    parser.add_argument("--output-dir", type=Path,
                        default=Path("results/clustering_independent"))
    parser.add_argument("--penalty", type=float, default=0.05,
                        help="Illustrative penalty coefficient λ (default 0.05)")
    args = parser.parse_args()
    if args.penalty <= 0:
        parser.error("--penalty must be > 0")
    for p in args.inputs:
        if not p.is_file():
            parser.error(f"Missing CSV: {p}")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    byclass, details = run_cases(args.inputs, args.penalty)
    if len(details) != 216:
        print(f"Внимание: ожидается 216 сценариев, получено {len(details)}")
    group_count_chart(byclass, args.output_dir / "group_counts_comparison.png",
                      args.penalty)
    leader_frequency_chart(byclass, args.output_dir / "leader_frequency.png",
                           args.penalty)
    penalty_sensitivity_chart(byclass, args.output_dir / "penalty_sensitivity.png")
    for slug, category in CLASSES:
        cases = byclass[slug]
        # Prefer differences between CL and independent Jenks leader groups.
        example = next((c for c in cases if
                        first_group(c, c["cl"]) != first_group(c, c["min"])),
                       next((c for c in cases if len(c["cl"]) != len(c["min"])),
                            next((c for c in cases if c["cl"] != c["min"]), cases[0])))
        example_chart(example, category,
                      args.output_dir / f"example_{slug}.png", args.penalty)
    write_csv(args.output_dir / "comparison_by_scenario.csv", details)
    for slug, category in CLASSES:
        subset = [r for r in details if r["class"] == slug]
        kdiff_min = sum(r["cl_groups"] != r["jenks_min_groups"] for r in subset)
        kdiff_pen = sum(r["cl_groups"] != r["jenks_penalty_groups"] for r in subset)
        ldiff_min = sum(r["cl_vs_min_same_leaders"] is False for r in subset)
        ldiff_pen = sum(r["cl_vs_pen_same_leaders"] is False for r in subset)
        print(f"{category}: {len(subset)} сценария; CL/Jenks-мин "
              f"разное число групп {kdiff_min}, разная группа лидеров {ldiff_min}; "
              f"CL/Jenks-штраф разное число групп {kdiff_pen}, "
              f"разная группа лидеров {ldiff_pen}")
    print(f"Результаты: {args.output_dir}")


if __name__ == "__main__":
    main()
