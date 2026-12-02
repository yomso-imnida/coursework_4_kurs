#!/usr/bin/env python3
"""Quantitative analysis of gaps between groups of scheduling heuristics.

Reads the same three experiment CSVs as explore_clustering.py. No scheduling
runs, input edits or final choice of clustering method.

For adjacent, ordered groups Gi, Gi+1:
    gap_i = (min Cmax(Gi+1) - max Cmax(Gi)) / Cmax(MISF) * 100.
A group's span (compactness) is:
    span_i = (max Cmax(Gi) - min Cmax(Gi)) / Cmax(MISF) * 100.
Both quantities are expressed in percentage points relative to scenario MISF.
The 3% constraint applies to group span, NOT to the gap between groups.
A scenario with one group has no gap and is excluded from gap statistics.

Uses the four existing partition variants: Complete Linkage, Jenks with CL
count, Jenks with fewest feasible groups, Jenks with a research penalty.
Requires matplotlib, clustering_methods_pilot.py and
compare_independent_clustering.py in the same scripts/ directory.
"""

import argparse
import csv
import math
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from clustering_methods_pilot import DEFAULT_INPUTS, LABELS
import compare_independent_clustering as independent

METHODS = (
    ("cl", "Complete Linkage"),
    ("jenks", "Jenks: число групп CL"),
    ("min", "Jenks: минимум групп"),
    ("pen", "Jenks: штраф"),
)
CLASSES = independent.CLASSES


def percentile(values, pct):
    """Linear interpolation at a percentile (0...100)."""
    if not values:
        return None
    sorted_values = sorted(values)
    position = (len(sorted_values) - 1) * pct / 100
    left = math.floor(position)
    right = math.ceil(position)
    return sorted_values[left] + (sorted_values[right] - sorted_values[left]) * (position - left)


def stats(values):
    """Return a self-contained summary; empty lists yield empty cells."""
    if not values:
        return {key: None for key in ("mean", "p25", "median", "p75", "p90", "max")}
    return {
        "mean": sum(values) / len(values),
        "p25": percentile(values, 25),
        "median": percentile(values, 50),
        "p75": percentile(values, 75),
        "p90": percentile(values, 90),
        "max": max(values),
    }


def fmt(value, digits=2):
    return "—" if value is None else f"{value:.{digits}f}"


def csv_write(path, rows):
    if not rows:
        raise ValueError(f"No results for {path.name}")
    with path.open("w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def analyze(byclass):
    scenarios, boundaries = [], []
    for slug, _ in CLASSES:
        for case in byclass[slug]:
            c_misf = case["c_misf"]
            names, values = case["names"], case["values"]
            graph, processors, cr, delay = case["key"]
            for method, method_label in METHODS:
                groups = case[method]
                independent.assert_partition(case, groups)
                ordered = sorted(groups, key=lambda group: min(values[i] for i in group))
                bounds = [(min(values[i] for i in g), max(values[i] for i in g)) for g in ordered]
                spans = [100 * (hi - lo) / c_misf for lo, hi in bounds]
                gaps = [100 * (bounds[i + 1][0] - bounds[i][1]) / c_misf
                        for i in range(len(bounds) - 1)]
                if any(s > 3.0 + 1e-7 for s in spans):
                    raise AssertionError(f"Exceeded 3% span: {slug}, {case['key']}, {method}")
                if any(g < -1e-7 for g in gaps):
                    raise AssertionError(f"Groups overlap: {slug}, {case['key']}, {method}")
                if any(sorted(g) != list(range(min(g), max(g) + 1)) for g in ordered):
                    raise AssertionError(f"Non-contiguous groups: {slug}, {case['key']}, {method}")
                common = {
                    "class": slug,
                    "graph": graph,
                    "processors": processors,
                    "cr": cr,
                    "delay": delay,
                    "method": method,
                    "method_label": method_label,
                    "misf": c_misf,
                    "k_absolute": case["k"],
                    "group_count": len(ordered),
                }
                first_group = ordered[0]
                scenarios.append({
                    **common,
                    "leader_group_heuristics": "; ".join(LABELS[names[i]] for i in first_group),
                    "leader_group_width_pct": spans[0],
                    "first_gap_pct": gaps[0] if gaps else None,
                    "first_gap_absolute": (bounds[1][0] - bounds[0][1]) if gaps else None,
                    "number_of_gaps": len(gaps),
                    "mean_gap_pct": sum(gaps) / len(gaps) if gaps else None,
                    "largest_gap_pct": max(gaps) if gaps else None,
                    "mean_group_width_pct": sum(spans) / len(spans),
                })
                for i, group in enumerate(ordered):
                    next_gap = bounds[i + 1][0] - bounds[i][1] if i < len(gaps) else None
                    boundaries.append({
                        **common,
                        "group_rank": i + 1,
                        "group_heuristics": "; ".join(LABELS[names[index]] for index in group),
                        "group_size": len(group),
                        "group_min_cmax": bounds[i][0],
                        "group_max_cmax": bounds[i][1],
                        "width_absolute": bounds[i][1] - bounds[i][0],
                        "width_pct_misf": spans[i],
                        "gap_to_next_absolute": next_gap,
                        "gap_to_next_pct_misf": gaps[i] if i < len(gaps) else None,
                    })
    return scenarios, boundaries


def aggregate(byclass, scenarios, boundaries):
    groups_by_class_method = defaultdict(list)
    gap_by_class_method_rank = defaultdict(list)
    for row in scenarios:
        groups_by_class_method[(row["class"], row["method"])].append(row)
    for row in boundaries:
        gap = row["gap_to_next_pct_misf"]
        if gap is not None:
            gap_by_class_method_rank[(row["class"], row["method"], row["group_rank"])].append(gap)

    main_summary, transition_summary = [], []
    for slug, _ in CLASSES:
        for method, label in METHODS:
            rows = groups_by_class_method[(slug, method)]
            first_gaps = [r["first_gap_pct"] for r in rows if r["first_gap_pct"] is not None]
            widths = [r["leader_group_width_pct"] for r in rows]
            all_gaps = [gap for (c, m, _), vals in gap_by_class_method_rank.items()
                        if c == slug and m == method for gap in vals]
            fs, ws, as_ = stats(first_gaps), stats(widths), stats(all_gaps)
            main_summary.append({
                "class": slug, "method": method, "method_label": label,
                "scenarios": len(rows),
                "single_group_scenarios": len(rows) - len(first_gaps),
                "scenarios_with_first_gap": len(first_gaps),
                "first_gap_median_pct": fs["median"],
                "first_gap_mean_pct": fs["mean"],
                "first_gap_p25_pct": fs["p25"],
                "first_gap_p75_pct": fs["p75"],
                "first_gap_p90_pct": fs["p90"],
                "first_gap_max_pct": fs["max"],
                "first_gap_at_most_3pct_share": (100 * sum(x <= 3.0 + 1e-10 for x in first_gaps) / len(first_gaps))
                if first_gaps else None,
                "leader_group_width_median_pct": ws["median"],
                "leader_group_width_p75_pct": ws["p75"],
                "all_gaps_count": len(all_gaps),
                "all_gaps_median_pct": as_["median"],
                "all_gaps_p90_pct": as_["p90"],
            })
            for rank in range(1, 7):
                vals = gap_by_class_method_rank[(slug, method, rank)]
                if not vals:
                    continue
                vstats = stats(vals)
                transition_summary.append({
                    "class": slug, "method": method, "method_label": label,
                    "transition": f"G{rank}->G{rank+1}",
                    "rank": rank,
                    "scenario_count": len(vals),
                    "median_gap_pct": vstats["median"],
                    "mean_gap_pct": vstats["mean"],
                    "p25_gap_pct": vstats["p25"],
                    "p75_gap_pct": vstats["p75"],
                    "p90_gap_pct": vstats["p90"],
                    "max_gap_pct": vstats["max"],
                })
    return main_summary, transition_summary


def first_gap_chart(scenarios, out, penalty):
    """Three panels: distribution of separation between first and second groups."""
    fig, axes = plt.subplots(3, 1, figsize=(12.5, 12.5), sharex=False)
    colors = plt.rcParams["axes.prop_cycle"].by_key()["color"]
    for ax, (slug, label) in zip(axes, CLASSES):
        subsets = [[r["first_gap_pct"] for r in scenarios
                    if r["class"] == slug and r["method"] == method
                    and r["first_gap_pct"] is not None]
                   for method, _ in METHODS]
        if not all(subsets):
            raise AssertionError(f"No first-gap observations: {slug}")
        display = [f"{name} (n={len(vals)})" for (_, name), vals in zip(METHODS, subsets)]
        artists = ax.boxplot(subsets, vert=False, patch_artist=True, tick_labels=display,
                             showmeans=True, meanprops={"marker": "D", "markersize": 4},
                             flierprops={"marker": ".", "markersize": 3, "alpha": 0.5})
        for patch, color in zip(artists["boxes"], colors):
            patch.set_facecolor(color)
            patch.set_alpha(0.35)
        ax.invert_yaxis()
        ax.set_title(label, loc="left", fontsize=12)
        ax.set_ylabel("Метод кластеризации")
        ax.set_xlabel("Разрыв Г1 → Г2, % от Cmax(MISF)")
        ax.set_xlim(left=-0.04)
        ax.grid(axis="x", alpha=0.25)
        ax.set_axisbelow(True)
    fig.suptitle("Насколько вторая группа отстаёт от группы лидеров?\n"
                 "Коробки: медиана и квартильный разброс; ромб: среднее",
                 fontsize=16)
    fig.subplots_adjust(hspace=0.68, top=0.89, bottom=0.07, left=0.29, right=0.98)
    fig.savefig(out, dpi=185, bbox_inches="tight")
    plt.close(fig)


def transition_chart(transition_summary, out):
    """Three panels: gap medians and IQR for every existing adjacent transition."""
    fig, axes = plt.subplots(3, 1, figsize=(13.2, 13.2), sharex=False)
    colors = plt.rcParams["axes.prop_cycle"].by_key()["color"]
    for ax, (slug, label) in zip(axes, CLASSES):
        max_rank = max((r["rank"] for r in transition_summary
                        if r["class"] == slug and r["scenario_count"] >= 5), default=1)
        for method_id, (method, name) in enumerate(METHODS):
            # A median based on one or two observations is misleading on a chart.
            # Keep all transitions, including rare ones, in transition_summary.csv.
            found = [r for r in transition_summary if r["class"] == slug and r["method"] == method
                     and r["scenario_count"] >= 5]
            found.sort(key=lambda x: x["rank"])
            xs = [r["rank"] + (method_id - 1.5) * 0.14 for r in found]
            ys = [r["median_gap_pct"] for r in found]
            error_down = [r["median_gap_pct"] - r["p25_gap_pct"] for r in found]
            error_up = [r["p75_gap_pct"] - r["median_gap_pct"] for r in found]
            ax.errorbar(xs, ys, yerr=[error_down, error_up], fmt="o-", linewidth=1.6,
                        markersize=5, capsize=3, color=colors[method_id], label=name)
        ax.set_xticks(range(1, max_rank + 1), [f"Г{i} → Г{i+1}" for i in range(1, max_rank + 1)])
        ax.set_ylabel("Медианный разрыв, % от MISF")
        ax.set_xlabel("Переход между соседними группами")
        ax.set_title(label, loc="left", fontsize=12)
        ax.set_ylim(bottom=0)
        ax.grid(axis="y", alpha=0.25)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", bbox_to_anchor=(0.5, 0.015), ncol=4, fontsize=10)
    fig.suptitle("Разрывы между последовательными группами\n"
                 "Медиана и Q1–Q3; показаны переходы с ≥5 сценариями", fontsize=16)
    fig.subplots_adjust(hspace=0.55, top=0.89, bottom=0.10, left=0.10, right=0.98)
    fig.savefig(out, dpi=185, bbox_inches="tight")
    plt.close(fig)


def compactness_chart(scenarios, out):
    """Groups can be narrow but far from their neighbors; all cases, three panels."""
    fig, axes = plt.subplots(1, 3, figsize=(16.5, 5.2), sharex=False, sharey=False)
    colors = plt.rcParams["axes.prop_cycle"].by_key()["color"]
    markers = ("o", "s", "^", "x")
    for ax, (slug, label) in zip(axes, CLASSES):
        for method_id, (method, method_label) in enumerate(METHODS):
            chosen = [r for r in scenarios if r["class"] == slug and r["method"] == method
                      and r["first_gap_pct"] is not None]
            ax.scatter([r["leader_group_width_pct"] for r in chosen],
                       [r["first_gap_pct"] for r in chosen],
                       alpha=0.65, s=24, marker=markers[method_id],
                       label=method_label, color=colors[method_id])
        ax.set_title(label)
        ax.set_xlabel("Ширина группы лидеров, % от MISF")
        ax.set_ylabel("Разрыв до Г2, % от MISF")
        ax.set_xlim(-0.1, 3.15)
        ax.set_ylim(bottom=-0.25)
        ax.grid(alpha=0.18)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", bbox_to_anchor=(0.5, 0.01), ncol=4, fontsize=9)
    fig.suptitle("Кучность группы лидеров и отрыв от следующей группы\n"
                 "Каждая точка — сценарий с Г2; одинаковые разбиения дают совпадающие точки", fontsize=15)
    fig.subplots_adjust(left=0.07, right=0.99, top=0.80, bottom=0.23, wspace=0.35)
    fig.savefig(out, dpi=185, bbox_inches="tight")
    plt.close(fig)


def write_readme(out, summary, transition, penalty):
    lines = [
        "# Разрывы между группами эвристик (исследовательский анализ)",
        "",
        "Использованы те же 216 сценариев (по 72 для каждого из трёх классов графов) ",
        "и семь эвристик. Исходные данные и исходники C++ не изменяются.",
        "",
        "**Разрыв между соседними группами:**",
        "",
        "`gap(Gi, Gi+1) = 100 * (min Cmax(Gi+1) - max Cmax(Gi)) / Cmax(MISF)`.",
        "",
        "**Ширина группы:**",
        "",
        "`width(Gi) = 100 * (max Cmax(Gi) - min Cmax(Gi)) / Cmax(MISF)`.",
        "",
        "Единица измерения обеих величин — проценты от MISF в том же сценарии.",
        "Ограничение `width ≤ 3%` относится к **ширине группы**, а не к расстоянию между группами.",
        "Если в сценарии одна группа, соседней группы нет: разрыв **не определён**, ",
        "поэтому такой сценарий не учитывается при вычислении медианного разрыва.",
        "",
        "**Методы:** Complete Linkage; ограниченный Jenks с числом групп CL;",
        "Jenks с минимальным допустимым числом групп; Jenks со штрафом",
        f"`λ={penalty:g}` (исследовательское значение). Ни один метод не выбран окончательно.",
        "",
        "## Разрыв между первой и второй группами",
        "",
        "Медиана и интерквартильный разброс рассчитаны только для сценариев с Г2.",
        "",
        "| Класс графов | Метод | Всего сценариев | Сценариев с Г2 | Медиана разрыва, % MISF | Q1–Q3, % MISF | Медианная ширина Г1, % MISF |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    class_names = dict(CLASSES)
    for row in summary:
        lines.append(
            f"| {class_names[row['class']]} | {row['method_label']} | {row['scenarios']} | "
            f"{row['scenarios_with_first_gap']} | {fmt(row['first_gap_median_pct'])} | "
            f"{fmt(row['first_gap_p25_pct'])}–{fmt(row['first_gap_p75_pct'])} | "
            f"{fmt(row['leader_group_width_median_pct'])} |"
        )
    lines.extend([
        "",
        "Важно: сравнение медиан описательное. Если число групп разное, набор сценариев",
        "с существующей Г2 тоже может различаться. Нельзя считать разницу медиан",
        "самостоятельным доказательством превосходства метода.",
        "",
        "## Что на диаграммах",
        "",
        "- `first_gap_distribution.png` — распределение разрыва Г1 → Г2 для всех методов и классов.",
        "- `gap_by_transition.png` — медианный разрыв Г1→Г2, Г2→Г3 и т. д. (усики Q1–Q3);",
        "  показаны лишь переходы с 5 и более сценариями. Полные данные есть в CSV.",
        "- `gap_vs_group_width.png` — соотношение ширины первой группы и отрыва до второй.",
        "",
        "## Таблицы для проверки",
        "",
        "- `scenario_gaps.csv` — по одному результату на сценарий и метод (864 строки).",
        "- `group_boundaries.csv` — границы каждой группы, ширина и разрыв до следующей.",
        "- `gap_summary.csv` — сводные показатели по классам графов и методам.",
        "- `transition_summary.csv` — статистики для каждого перехода между группами.",
        "",
        "## Методическая оговорка",
        "",
        "Разрыв означает расстояние между **ближайшими границами** двух групп,",
        "а не разницу их средних или разницу между лучшей эвристикой и худшей.",
        "Например, Г1=[100, 102], Г2=[109, 112]: разрыв=109−102=7,",
        "ширина Г1=102−100=2. Нормировать нужно на MISF того же сценария.",
        "",
    ])
    out.write_text("\n".join(line.rstrip() for line in lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", nargs=3, type=Path, default=list(DEFAULT_INPUTS),
                        help="Triangular, layered and random input CSVs, in this order")
    parser.add_argument("--output-dir", type=Path, default=Path("results/clustering_gaps"))
    parser.add_argument("--penalty", type=float, default=0.05,
                        help="Exploratory Jenks penalty λ; default: 0.05")
    args = parser.parse_args()
    if args.penalty <= 0:
        parser.error("--penalty must be greater than zero")
    for p in args.inputs:
        if not p.is_file():
            parser.error(f"CSV not found: {p}")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    byclass, _ = independent.run_cases(args.inputs, args.penalty)
    scenarios, boundaries = analyze(byclass)
    summary, transitions = aggregate(byclass, scenarios, boundaries)
    if len(scenarios) != 4 * sum(len(v) for v in byclass.values()):
        raise AssertionError("Expected one scenario/method row")
    csv_write(args.output_dir / "scenario_gaps.csv", scenarios)
    csv_write(args.output_dir / "group_boundaries.csv", boundaries)
    csv_write(args.output_dir / "gap_summary.csv", summary)
    csv_write(args.output_dir / "transition_summary.csv", transitions)
    first_gap_chart(scenarios, args.output_dir / "first_gap_distribution.png", args.penalty)
    transition_chart(transitions, args.output_dir / "gap_by_transition.png")
    compactness_chart(scenarios, args.output_dir / "gap_vs_group_width.png")
    write_readme(args.output_dir / "summary.md", summary, transitions, args.penalty)
    print(f"Сценариев: {sum(len(v) for v in byclass.values())}; методов: 4; результатов: {len(scenarios)}.")
    for slug, label in CLASSES:
        print(f"{label}:")
        for s in summary:
            if s["class"] == slug:
                print(f"  {s['method_label']}: с Г2 {s['scenarios_with_first_gap']}/"
                      f"{s['scenarios']}, медианный разрыв Г1→Г2 = "
                      f"{fmt(s['first_gap_median_pct'])}% от MISF")
    print(f"Готово: 3 диаграммы, 4 CSV и summary.md в {args.output_dir}")


if __name__ == "__main__":
    main()
