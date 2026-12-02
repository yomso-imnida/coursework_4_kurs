#!/usr/bin/env python3
"""Compare heuristic schedule quality with the best result per scenario.

For each graph class and each heuristic, plot the distribution of
100 * (Cmax(heuristic) - min(Cmax(all heuristics))) / Cmax(MISF).

A scenario is (graph, processors, CR, delay, random seed). Different graph
sizes within one class contribute equally: one observation per scenario.
This script only reads existing CSV results and creates figures/CSVs.
"""

import argparse
import csv
import math
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

ROOT = Path(__file__).resolve().parent.parent

HEURISTICS = (
    "misf", "eft", "est", "edfbase", "edfb_misf", "edffollow", "edff_misf",
)
LABELS = {
    "misf": "MISF",
    "eft": "EFT",
    "est": "EST",
    "edfbase": "EDFBase",
    "edfb_misf": "EDFBase+MISF",
    "edffollow": "EDFFollow",
    "edff_misf": "EDFFollow+MISF",
}
CLASSES = (
    ("triangular", "Треугольные графы", "cr_experiments.csv"),
    ("layered", "Слоистые графы", "layered_experiments.csv"),
    ("random", "Случайные графы", "random_experiments.csv"),
)
# Half-open intervals: [0,5), [5,10), ..., [30,+infinity).
EDGES = (0, 5, 10, 15, 20, 25, 30, math.inf)
BIN_LABELS = ("0–<5%", "5–<10%", "10–<15%", "15–<20%",
              "20–<25%", "25–<30%", "≥30%")
COLORS = ("#9671b8", "#d85d61", "#47a56e", "#f1a94b",
          "#6eadd3", "#b18c74", "#707988")


def load_scenarios(path):
    """Return complete seven-heuristic scenarios, rejecting malformed CSV data."""
    if not path.is_file():
        raise ValueError(f"Нет CSV: {path}")

    groups = defaultdict(dict)
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        required = {"graph", "processors", "cr", "delay", "heuristic",
                    "random", "status", "schedule_time"}
        if not reader.fieldnames or not required.issubset(reader.fieldnames):
            raise ValueError(f"Неверные столбцы CSV: {path}")

        for row_number, row in enumerate(reader, 2):
            if row["status"] != "PASS":
                raise ValueError(f"Неуспешная строка {row_number} в {path}")
            try:
                key = (row["graph"], int(row["processors"]),
                       float(row["cr"]), int(row["delay"]), int(row["random"]))
                heuristic = row["heuristic"]
                value = float(row["schedule_time"])
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Ошибка данных в строке {row_number} ({path})") from exc
            if heuristic not in HEURISTICS:
                raise ValueError(f"Неизвестная эвристика {heuristic} в {path}")
            if not math.isfinite(value) or value <= 0:
                raise ValueError(f"Некорректная длительность в строке {row_number}")
            if heuristic in groups[key]:
                raise ValueError(f"Дубликат сценария {key} / {heuristic}")
            groups[key][heuristic] = value

    if not groups:
        raise ValueError(f"CSV пуст: {path}")
    for key, values in groups.items():
        missing = set(HEURISTICS) - set(values)
        if missing:
            raise ValueError(f"В сценарии {key} отсутствуют {sorted(missing)}")
    return groups


def bin_number(percent):
    if percent < -1e-8:
        raise ValueError(f"Отрицательное отставание: {percent}")
    percent = max(0.0, percent)
    for i, upper in enumerate(EDGES[1:]):
        if percent < upper:
            return i
    raise AssertionError("Последний интервал должен быть бесконечным")


def summarize_class(scenarios):
    """Collect per-heuristic deviations and reproducible per-scenario records."""
    values_by_h = {h: [] for h in HEURISTICS}
    records = []
    for (graph, processors, cr, delay, seed), schedules in sorted(scenarios.items()):
        best = min(schedules.values())
        baseline = schedules["misf"]
        for h in HEURISTICS:
            # Same denominator (MISF) for all seven heuristics in one scenario.
            gap = max(0.0, (schedules[h] - best) * 100.0 / baseline)
            values_by_h[h].append(gap)
            records.append({
                "graph": graph, "processors": processors, "cr": cr,
                "delay": delay, "random": seed, "heuristic": h,
                "schedule_time": f"{schedules[h]:.12g}",
                "best_time": f"{best:.12g}",
                "misf_time": f"{baseline:.12g}",
                "lag_percent_of_misf": f"{gap:.9f}",
                "interval": BIN_LABELS[bin_number(gap)],
            })
    return values_by_h, records


def pie(ax, counts, title, min_label_percent=7):
    total = sum(counts)
    assert total > 0
    positions = [i for i, count in enumerate(counts) if count]
    nonzero_counts = [counts[i] for i in positions]
    nonzero_colors = [COLORS[i] for i in positions]
    ax.pie(
        nonzero_counts, colors=nonzero_colors, startangle=90,
        counterclock=False,
        wedgeprops={"edgecolor": "white", "linewidth": 1.4},
        autopct=lambda pct: f"{pct:.1f}%" if pct >= min_label_percent else "",
        pctdistance=0.69, textprops={"fontsize": 9, "color": "#24202b"},
    )
    ax.set_title(title, fontsize=11, weight="semibold", pad=9)
    ax.set_aspect("equal")


def draw_individual(path, class_title, heuristic, counts, n):
    fig, ax = plt.subplots(figsize=(7.1, 6.1), facecolor="#fffaf8")
    ax.set_facecolor("#fffaf8")
    pie(ax, counts, LABELS[heuristic], min_label_percent=4)
    fig.suptitle(f"{class_title} · отставание от лидера", fontsize=14,
                 weight="semibold", y=0.96)
    fig.text(0.5, 0.085, f"{n} сценариев · проценты от Cmax(MISF)",
             ha="center", fontsize=9, color="#56505c")
    handles = [Patch(color=color, label=label)
               for label, color in zip(BIN_LABELS, COLORS)]
    fig.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.5, 0.12),
               ncol=4, frameon=False, fontsize=9)
    fig.subplots_adjust(left=0.08, right=0.92, top=0.84, bottom=0.25)
    fig.savefig(path, dpi=190, facecolor=fig.get_facecolor())
    plt.close(fig)


def draw_overview(path, class_title, counts_by_h, n):
    fig, axes = plt.subplots(2, 4, figsize=(17.5, 9.0), facecolor="#fffaf8")
    for ax, heuristic in zip(axes.flat, HEURISTICS):
        ax.set_facecolor("#fffaf8")
        pie(ax, counts_by_h[heuristic], LABELS[heuristic], min_label_percent=6)
    axes.flat[-1].axis("off")
    handles = [Patch(facecolor=color, label=label)
               for label, color in zip(BIN_LABELS, COLORS)]
    fig.suptitle(f"{class_title}: отставание эвристик от лучшего расписания",
                 fontsize=17, weight="semibold", y=0.97)
    fig.text(0.5, 0.91,
             f"{n} сценариев на эвристику · отставание в % от Cmax(MISF)",
             ha="center", fontsize=11, color="#56505c")
    fig.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.5, 0.023),
               ncol=7, frameon=False, fontsize=10)
    fig.subplots_adjust(left=0.035, right=0.98, top=0.85, bottom=0.12,
                        wspace=0.17, hspace=0.34)
    fig.savefig(path, dpi=170, facecolor=fig.get_facecolor())
    plt.close(fig)


def save_csv(path, rows, columns):
    with path.open("w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--triangular", type=Path,
                        default=ROOT / "results/cr_experiments.csv")
    parser.add_argument("--layered", type=Path,
                        default=ROOT / "results/layered_experiments.csv")
    parser.add_argument("--random", type=Path,
                        default=ROOT / "results/random_experiments.csv")
    parser.add_argument("--output-dir", type=Path,
                        default=ROOT / "results/lag_pies")
    args = parser.parse_args()

    input_paths = {"triangular": args.triangular,
                   "layered": args.layered, "random": args.random}
    # Validate all inputs before creating any outputs.
    datasets = {}
    for slug, title, _ in CLASSES:
        datasets[slug] = load_scenarios(input_paths[slug])

    args.output_dir.mkdir(parents=True, exist_ok=True)
    all_records = []
    summaries = []
    for slug, title, _ in CLASSES:
        scenarios = datasets[slug]
        deviations, records = summarize_class(scenarios)
        all_records.extend({"class": slug, **r} for r in records)
        count_by_h = {}
        for h in HEURISTICS:
            values = deviations[h]
            counts = dict(Counter(bin_number(x) for x in values))
            bins = [counts.get(i, 0) for i in range(len(BIN_LABELS))]
            count_by_h[h] = bins
            draw_individual(args.output_dir / f"{slug}_{h}.png",
                            title, h, bins, len(values))
            summaries.append({
                "class": slug, "heuristic": h, "scenarios": len(values),
                **{f"count_{i}": n for i, n in enumerate(bins)},
                **{f"share_{i}_percent": f"{n / len(values) * 100:.4f}"
                   for i, n in enumerate(bins)},
                "mean_lag_percent": f"{mean(values):.4f}",
                "median_lag_percent": f"{median(values):.4f}",
                "max_lag_percent": f"{max(values):.4f}",
            })
            if sum(bins) != len(scenarios):
                raise AssertionError(f"Количество сценариев не совпало: {slug}/{h}")
        overview = args.output_dir / f"{slug}_overview.png"
        draw_overview(overview, title, count_by_h, len(scenarios))
        print(f"{title}: {len(scenarios)} сценариев, 7 диаграмм; обзор: {overview}")

    save_csv(args.output_dir / "summary.csv", summaries, list(summaries[0]))
    save_csv(args.output_dir / "deviations.csv", all_records, list(all_records[0]))
    print(f"Готово: 21 PNG + 3 обзорных PNG + 2 CSV в {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
