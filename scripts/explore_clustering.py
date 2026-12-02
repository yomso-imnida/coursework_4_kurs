#!/usr/bin/env python3
"""Explore 3%-MISF-bounded clustering for triangular, layered, and random graphs.

Produces exactly two example diagrams for each graph class (six total), plus:
  group_counts.png, jenks_error_curve.png: first-stage investigation;
  group_counts_comparison.png, leader_frequency.png,
  penalty_sensitivity.png: independent group-count comparison;
  comparisons.csv, candidate_counts.csv, comparison_by_scenario.csv,
  leader_frequency.csv, summary.md: reproducible numeric and readable reports.

For each scenario all methods satisfy max(Cmax)-min(Cmax) <= 3% of MISF.
The penalty for Jenks is EXPERIMENTAL, not a confirmed final choice.
Requires matplotlib, clustering_methods_pilot.py, and
compare_independent_clustering.py in scripts/.
Original CSVs, C++ sources, and previous plots are never modified.
"""

import argparse
import csv
from collections import Counter
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

from clustering_methods_pilot import DEFAULT_INPUTS, LABELS, constrained_jenks
import compare_independent_clustering as independent

SHORT_NAMES = {
    "misf": "MISF",
    "eft": "EFT",
    "est": "EST",
    "edfbase": "EDFBase",
    "edfb_misf": "EDFBase\n+MISF",
    "edffollow": "EDFFollow",
    "edff_misf": "EDFFollow\n+MISF",
}
CLASS_NAMES = ("Треугольные", "Слоистые", "Случайные")
OUTPUT = Path("results/clustering_exploration")


def group_sse(values, groups):
    return sum(
        sum((values[i] - sum(values[j] for j in g) / len(g)) ** 2 for i in g)
        for g in groups
    )


def group_ids(groups, length):
    indexes = [-1] * length
    for group_index, group in enumerate(groups, 1):
        for item in group:
            indexes[item] = group_index
    assert all(i > 0 for i in indexes)
    return indexes


def group_averages(case, groups):
    return [sum(case["values"][i] for i in g) / len(g) for g in groups]


def draw_comparison(case, output, category, penalty):
    """Show the four interpretations of the same seven Cmax values."""
    names, values = case["names"], case["values"]
    methods = (
        ("Complete Linkage", case["cl"]),
        ("Jenks, число групп CL", case["jenks"]),
        ("Jenks, минимум групп", case["min"]),
        (f"Jenks, штраф λ={penalty:g}", case["pen"]),
    )
    colors = plt.rcParams["axes.prop_cycle"].by_key()["color"]
    fig, ax = plt.subplots(figsize=(13.8, 6.8))
    for row, (title, groups) in enumerate(methods):
        ids = group_ids(groups, len(values))
        y = 3 - row
        for column, group_id in enumerate(ids):
            ax.add_patch(Rectangle(
                (column - 0.47, y - 0.34), 0.94, 0.68,
                facecolor=colors[(group_id - 1) % len(colors)],
                alpha=0.25, edgecolor="black", linewidth=0.8,
            ))
            ax.text(column, y, f"Г{group_id}", ha="center",
                    va="center", fontsize=12, fontweight="bold")
    ax.set_xlim(-0.55, len(values) - 0.45)
    ax.set_ylim(-0.74, 4.12)
    ax.set_xticks(range(len(values)), [SHORT_NAMES[n] for n in names], fontsize=10)
    ax.set_yticks([3, 2, 1, 0], [name for name, _ in methods], fontsize=10)
    ax.set_xlabel("Эвристика")
    ax.set_ylabel("Метод кластеризации")
    ax.tick_params(axis="both", length=0)
    ax.spines[:].set_visible(False)
    for i, value in enumerate(values):
        ax.text(i, 3.64, independent.format_number(value), ha="center", va="center",
                fontsize=10, fontweight="bold")
    g, p, cr, delay = case["key"]
    ax.set_title(
        f"{category}: {g}, P={p}, CR={cr:g}, задержка={delay}\n"
        f"MISF={independent.format_number(case['c_misf'])}, "
        f"k=3% от MISF = {independent.format_number(case['k'], 2)}",
        fontsize=13, pad=23,
    )
    fig.text(0.5, 0.025,
             "Верхние числа — Cmax; Г1 — группа лидеров. "
             "Номер группы сравнивается только внутри строки. "
             "Штраф Jenks — исследовательский параметр.",
             ha="center", fontsize=9.6)
    fig.subplots_adjust(left=0.20, right=0.98, top=0.76, bottom=0.15)
    fig.savefig(output, dpi=180, bbox_inches="tight")
    plt.close(fig)


def pick_examples(cases, maximum=2):
    """Choose distinct informative cases, even when fixed-count methods agree."""
    selected = []

    def add(case):
        if len(selected) < maximum and case not in selected:
            selected.append(case)

    # First show genuine disagreements under the SAME group count.
    for case in cases:
        if case["cl"] != case["jenks"]:
            add(case)

    # Then show differences when Jenks independently chooses its count.
    others = [case for case in cases
              if independent.first_group(case, case["cl"])
              != independent.first_group(case, case["pen"])]
    # Spread the CL group counts where possible; avoid two near-duplicates.
    others.sort(key=lambda c: (-len(c["cl"]), c["key"]))
    for case in others:
        if (not selected or len(case["cl"]) not in
                {len(existing["cl"]) for existing in selected}):
            add(case)
    for case in others:
        add(case)

    # Finally contrast a small and a large count for a class with no differences.
    for case in sorted(cases, key=lambda c: (-len(c["cl"]), c["key"])):
        if (not selected or len(case["cl"]) not in
                {len(existing["cl"]) for existing in selected}):
            add(case)
    for case in cases:
        add(case)
    return selected


def draw_group_count_chart(summaries, output):
    colors = plt.rcParams["axes.prop_cycle"].by_key()["color"]
    fig, ax = plt.subplots(figsize=(9, 5))
    bottom = [0] * len(summaries)
    for count in range(1, 8):
        heights = [s["distribution"][count] for s in summaries]
        ax.bar(range(len(summaries)), heights, bottom=bottom,
               label=f"{count} групп", color=colors[(count - 1) % len(colors)],
               width=0.64)
        for i, (height, offset) in enumerate(zip(heights, bottom)):
            if height:
                ax.text(i, offset + height / 2, str(height),
                        ha="center", va="center", fontsize=11)
        bottom = [b + h for b, h in zip(bottom, heights)]
    ax.set_xticks(range(len(summaries)), [s["label"] for s in summaries])
    ax.set_ylabel("Число сценариев")
    ax.set_xlabel("Класс графов")
    ax.set_title("Количество групп по Complete Linkage (порог = 3% от MISF)")
    ax.legend(ncol=4, loc="upper center", bbox_to_anchor=(0.5, -0.19))
    ax.set_ylim(0, max(bottom) * 1.09)
    fig.subplots_adjust(bottom=0.27)
    fig.savefig(output, dpi=180, bbox_inches="tight")
    plt.close(fig)


def draw_error_curves(summaries, output):
    fig, ax = plt.subplots(figsize=(9.5, 5.2))
    for summary in summaries:
        case = summary["example"]
        values, k = case["values"], case["k"]
        points = []
        for count in range(1, len(values) + 1):
            try:
                groups = constrained_jenks(values, count, k)
            except RuntimeError:
                continue
            # Dimensionless, comparable even across graph classes.
            error = group_sse(values, groups) / (len(values) * k * k)
            points.append((count, error))
        ax.plot([x for x, _ in points], [y for _, y in points],
                marker="o", label=f"{summary['label']} (CL={len(case['cl'])} гр.)")
    ax.set_xlabel("Заданное число групп в ограниченном Jenks")
    ax.set_ylabel("Внутригрупповая SSE / (7 · k²)")
    ax.set_title("Рост числа групп всегда снижает SSE\n"
                 "Поэтому одна лишь минимизация SSE не выбирает число групп")
    ax.set_xticks(range(1, 8))
    ax.grid(axis="y", alpha=0.3)
    ax.legend(loc="upper right")
    fig.tight_layout()
    fig.savefig(output, dpi=180)
    plt.close(fig)


def csv_write(path, columns, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def write_research_summary(outdir, byclass, penalty, chosen):
    """Human-readable, reproducible summary and leader-frequency CSV."""
    md = [
        "# Сравнение кластеризации эвристик (исследовательский этап)",
        "",
        "Все расчёты основаны на исходных CSV; планировщики не запускаются.",
        "В одном сценарии сравниваются 7 эвристик. "
        "Порог любой группы: max(Cmax) − min(Cmax) ≤ 0.03 × Cmax(MISF).",
        "",
        "**Методы:** Complete Linkage (CL); ограниченный Jenks при числе "
        "групп CL; независимый Jenks с минимальным допустимым числом групп "
        "и наименьшей SSE; независимый Jenks со штрафом "
        f"λ={penalty:g} за каждую дополнительную группу.",
        "",
        "**Оговорка:** λ — иллюстративный исследовательский параметр. "
        "Ни метод, ни коэффициент штрафа ещё не выбраны окончательно.",
        ""
    ]
    freq_rows = []
    total_cases = 0
    total_same_fixed = 0
    for slug, category in independent.CLASSES:
        cases = byclass[slug]
        total_cases += len(cases)
        fixed_same = sum(c["cl"] == c["jenks"] for c in cases)
        total_same_fixed += fixed_same
        counts = Counter(len(c["cl"]) for c in cases)
        diff_min_count = sum(len(c["cl"]) != len(c["min"]) for c in cases)
        diff_pen_count = sum(len(c["cl"]) != len(c["pen"]) for c in cases)
        diff_min_leaders = sum(independent.first_group(c, c["cl"])
                               != independent.first_group(c, c["min"])
                               for c in cases)
        diff_pen_leaders = sum(independent.first_group(c, c["cl"])
                               != independent.first_group(c, c["pen"])
                               for c in cases)
        md.extend([
            f"## {category} графы",
            "",
            f"- Сценариев: {len(cases)}.",
            "- Групп CL: " + ", ".join(
                f"{n}: {counts[n]}" for n in sorted(counts)) + ".",
            f"- CL и Jenks с числом групп CL совпали: "
            f"{fixed_same}/{len(cases)}.",
            f"- Разное число групп CL / Jenks-минимум: {diff_min_count}; "
            f"разная группа лидеров: {diff_min_leaders}.",
            f"- Разное число групп CL / Jenks-штраф: {diff_pen_count}; "
            f"разная группа лидеров: {diff_pen_leaders}.",
            "- Два выбранных примера: " +
            "; ".join(
                f"`{c['key'][0]}` (P={c['key'][1]}, "
                f"CR={c['key'][2]:g}, delay={c['key'][3]})"
                for c in chosen[slug]) + ".",
            "",
        ])
        for name in LABELS:
            counts_method = {
                method: sum(name in independent.first_group(c, c[method])
                            for c in cases)
                for method in ("cl", "min", "pen")
            }
            freq_rows.append({
                "class": slug,
                "heuristic": name,
                "scenarios": len(cases),
                "cl_leader_count": counts_method["cl"],
                "cl_leader_percent": round(
                    100 * counts_method["cl"] / len(cases), 4),
                "jenks_min_leader_count": counts_method["min"],
                "jenks_min_leader_percent": round(
                    100 * counts_method["min"] / len(cases), 4),
                "jenks_penalty_leader_count": counts_method["pen"],
                "jenks_penalty_leader_percent": round(
                    100 * counts_method["pen"] / len(cases), 4),
            })
    md.extend([
        "## Сводка",
        "",
        f"- Всего сценариев: {total_cases}.",
        f"- CL и Jenks с фиксированным числом групп совпали в "
        f"{total_same_fixed}/{total_cases} сценариях "
        f"({100 * total_same_fixed / total_cases:.1f}%).",
        "- `group_counts.png` — число групп по CL.",
        "- `jenks_error_curve.png` — SSE по числу групп Jenks.",
        "- `group_counts_comparison.png` — число групп по 3 независимым стратегиям.",
        "- `leader_frequency.png` — частота попадания эвристик в группу лидеров.",
        "- `penalty_sensitivity.png` — чувствительность результата к λ.",
        "- `example_<class>_1.png`, `example_<class>_2.png` — "
        "ровно 2 конкретных примера для каждого класса.",
        "- `comparisons.csv`, `candidate_counts.csv`, "
        "`comparison_by_scenario.csv`, `leader_frequency.csv` — "
        "табличные результаты для проверки.",
        "",
        "**Важно:** 0–5% на ранее построенных круговых диаграммах "
        "не равно попаданию в группу лидеров по порогу 3%.",
        ""
    ])
    (outdir / "summary.md").write_text("\n".join(md), encoding="utf-8")
    csv_write(outdir / "leader_frequency.csv", list(freq_rows[0]), freq_rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", nargs=3, type=Path,
                        default=list(DEFAULT_INPUTS),
                        help="Triangular, layered, random CSVs, in this order")
    parser.add_argument("--output-dir", type=Path, default=OUTPUT)
    parser.add_argument("--examples", type=int, default=2,
                        help="Number of examples per graph class (default: 2)")
    parser.add_argument("--penalty", type=float, default=0.05,
                        help="Exploratory Jenks penalty λ (default: 0.05)")
    args = parser.parse_args()
    if args.examples < 1:
        parser.error("--examples must be >= 1")
    if args.penalty <= 0:
        parser.error("--penalty must be > 0")
    for path in args.inputs:
        if not path.is_file():
            parser.error(f"Missing input: {path}")
    args.output_dir.mkdir(parents=True, exist_ok=True)

    # This one call independently calculates constrained Jenks partitions
    # and makes all methods available for the six example diagrams.
    byclass, independent_rows = independent.run_cases(
        args.inputs, args.penalty)

    summaries, comparisons, candidates, chosen = [], [], [], {}
    for (slug, label), path in zip(independent.CLASSES, args.inputs):
        cases = byclass[slug]
        distribution = Counter(len(case["cl"]) for case in cases)
        disagreements = [case for case in cases if case["cl"] != case["jenks"]]
        example = (disagreements[0] if disagreements
                   else next((c for c in cases if len(c["cl"]) >= 2), cases[0]))
        summaries.append({
            "label": label,
            "distribution": distribution,
            "example": example,
        })
        print(f"{label}: {len(cases)} сценариев, "
              f"число групп {dict(sorted(distribution.items()))}, "
              f"различия CL/Jenks при одинаковом числе групп: "
              f"{len(disagreements)}")
        for case in cases:
            graph, p, cr, delay = case["key"]
            comparisons.append({
                "class": slug, "graph": graph, "processors": p,
                "cr": cr, "delay": delay,
                "misf": case["c_misf"], "k": case["k"],
                "cl_count": len(case["cl"]),
                "same_groups": case["cl"] == case["jenks"],
                "cl_sse": group_sse(case["values"], case["cl"]),
                "jenks_sse": group_sse(case["values"], case["jenks"]),
            })
            for count, (_, normalized_sse) in sorted(case["valid"].items()):
                candidates.append({
                    "class": slug, "graph": graph, "processors": p,
                    "cr": cr, "delay": delay, "groups": count,
                    "normalized_sse": normalized_sse,
                })
        show = pick_examples(cases, args.examples)
        chosen[slug] = show
        for index, case in enumerate(show, 1):
            target = args.output_dir / f"example_{slug}_{index}.png"
            draw_comparison(case, target, label, args.penalty)
            print(f"  Пример: {target}")

    draw_group_count_chart(summaries, args.output_dir / "group_counts.png")
    draw_error_curves(summaries, args.output_dir / "jenks_error_curve.png")
    csv_write(args.output_dir / "comparisons.csv",
              list(comparisons[0]), comparisons)
    csv_write(args.output_dir / "candidate_counts.csv",
              list(candidates[0]), candidates)

    # Diagrams that previously existed only in the independent analysis.
    independent.group_count_chart(
        byclass, args.output_dir / "group_counts_comparison.png", args.penalty)
    independent.leader_frequency_chart(
        byclass, args.output_dir / "leader_frequency.png", args.penalty)
    independent.penalty_sensitivity_chart(
        byclass, args.output_dir / "penalty_sensitivity.png")
    independent.write_csv(
        args.output_dir / "comparison_by_scenario.csv", independent_rows)
    write_research_summary(args.output_dir, byclass, args.penalty, chosen)

    print(f"Готово: {len(comparisons)} сценариев, "
          f"{sum(len(v) for v in chosen.values())} примеров; "
          f"все диаграммы, CSV и summary.md в {args.output_dir}")


if __name__ == "__main__":
    main()
