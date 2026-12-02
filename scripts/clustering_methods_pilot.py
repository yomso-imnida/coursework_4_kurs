#!/usr/bin/env python3
"""Pilot: compare Complete Linkage and constrained Jenks on three graph classes.

For each (graph, processors, CR, delay) scenario:
  k = 0.03 * Cmax(MISF)
  each group's max(Cmax) - min(Cmax) must not exceed k.

Complete Linkage supplies the number of clusters; Jenks-like exact search
repartitions into that same number of contiguous clusters, minimizing within-
group squared errors while respecting the same k bound. THIS IS ONLY A
COMPARISON, NOT A FINAL ADOPTED HYBRID METHOD.

The script works with triangular, layered and random graph experiment CSVs.
No third-party dependencies, no modifications to original results.
"""

import argparse
import csv
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

EPS = 1e-8

DEFAULT_INPUTS = (
    Path("results/cr_experiments.csv"),
    Path("results/layered_experiments.csv"),
    Path("results/random_experiments.csv"),
)


def class_label(path):
    """Friendly labels for the known input CSVs, flexible for other files."""
    name = path.stem.lower()
    if name == "cr_experiments" or "triang" in name:
        return "TRIANGULAR / ТРЕУГОЛЬНЫЕ"
    if "layer" in name:
        return "LAYERED / СЛОИСТЫЕ"
    if "rand" in name or "random" in name:
        return "RANDOM / СЛУЧАЙНЫЕ"
    return path.stem
LABELS = {
    "misf": "MISF", "eft": "EFT", "est": "EST", "edfbase": "EDFBase",
    "edfb_misf": "EDFBase+MISF", "edffollow": "EDFFollow",
    "edff_misf": "EDFFollow+MISF",
}


def load_scenarios(path):
    scenarios = defaultdict(dict)
    with path.open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            if row["status"] != "PASS":
                raise ValueError(f"Non-PASS row: {row}")
            key = (row["graph"], int(row["processors"]), float(row["cr"]),
                   int(row["delay"]))
            heuristic = row["heuristic"]
            if heuristic not in LABELS or heuristic in scenarios[key]:
                raise ValueError(f"Unexpected/duplicate heuristic: {key}, {heuristic}")
            value = float(row["schedule_time"])
            if value <= 0:
                raise ValueError(f"Non-positive Cmax: {key}, {heuristic}")
            scenarios[key][heuristic] = value
    if not scenarios:
        raise ValueError(f"Empty CSV: {path}")
    for key, data in scenarios.items():
        if set(data) != set(LABELS):
            raise ValueError(f"Expected seven heuristics for {key}, got {sorted(data)}")
    return scenarios


def complete_linkage(values, k):
    clusters = [[i] for i in range(len(values))]
    while len(clusters) > 1:
        pairs = []
        for i in range(len(clusters)):
            for j in range(i + 1, len(clusters)):
                d = max(abs(values[a] - values[b]) for a in clusters[i]
                        for b in clusters[j])
                pairs.append((d, i, j))
        distance, i, j = min(pairs)
        if distance > k + EPS:
            break
        merged = sorted(clusters[i] + clusters[j])
        clusters = [c for t, c in enumerate(clusters) if t != i and t != j]
        clusters.append(merged)
        clusters.sort(key=lambda c: c[0])
    return clusters


def constrained_jenks(values, count, k):
    """Exact 1D minimum within-group SSE for a FIXED group count."""
    n = len(values)
    best = None
    for cuts in combinations(range(1, n), count - 1):
        bounds = (0,) + cuts + (n,)
        groups = [list(range(bounds[i], bounds[i + 1])) for i in range(count)]
        if any(values[g[-1]] - values[g[0]] > k + EPS for g in groups):
            continue
        error = sum(sum((values[i] - sum(values[j] for j in g) / len(g)) ** 2
                        for i in g) for g in groups)
        if best is None or error < best[0] - EPS:
            best = (error, groups)
    if best is None:
        raise RuntimeError("No constrained partition, unexpected")
    return best[1]


def analyze_case(key, data, pct):
    names = sorted(data, key=lambda h: (data[h], h))
    values = [data[h] for h in names]
    c_misf = data["misf"]
    k = pct / 100 * c_misf
    cl = complete_linkage(values, k)
    jenks = constrained_jenks(values, len(cl), k)
    return {"key": key, "names": names, "values": values, "c_misf": c_misf,
            "k": k, "cl": cl, "jenks": jenks}


def display(case):
    g, p, cr, delay = case["key"]
    values, names = case["values"], case["names"]
    print(f"\n  {g}, P={p}, CR={cr:g}, delay={delay}")
    print(f"  MISF={case['c_misf']:g}; k=0.03*MISF={case['k']:.2f}")
    print("  Values (Cmax / difference from best, % of MISF):")
    best = values[0]
    for name, value in zip(names, values):
        delta_pct = 100 * (value - best) / case["c_misf"]
        print(f"    {LABELS[name]:15s} {value:8g}   +{delta_pct:.2f}%")
    for method in ("cl", "jenks"):
        label = "Complete Linkage" if method == "cl" else "Constrained Jenks"
        parts = []
        for i, group in enumerate(case[method], 1):
            rendered = ", ".join(f"{LABELS[names[index]]}={values[index]:g}"
                                 for index in group)
            parts.append(f"G{i} {{{rendered}}}")
        print(f"  {label}: {' | '.join(parts)}")
    print("  Methods differ:", "YES" if case["cl"] != case["jenks"] else "NO")


def run(path, pct, example_count):
    scenarios = load_scenarios(path)
    cases = [analyze_case(key, data, pct) for key, data in sorted(scenarios.items())]
    distribution = Counter(len(c["cl"]) for c in cases)
    close = [c for c in cases if len(c["cl"]) == 1]
    # Prefer a close-but-not-identical case over seven identical durations.
    close.sort(key=lambda c: (c["values"][-1] == c["values"][0], c["key"]))
    distinct = [c for c in cases if len(c["cl"]) > 1 and c["cl"] == c["jenks"]
                and any(c["values"][b[0]] - c["values"][a[-1]] > c["k"]
                        for a, b in zip(c["cl"], c["cl"][1:]))]
    disagree = [c for c in cases if c["cl"] != c["jenks"]]
    print(f"\n{'=' * 80}\nCLASS: {class_label(path)}\nFILE: {path}\nSCENARIOS: {len(cases)}; k={pct:g}% of scenario MISF")
    print("GROUP COUNTS (Complete Linkage):", ", ".join(
        f"{n} groups: {distribution[n]}" for n in sorted(distribution)))
    print(f"CLOSE: {len(close)}; CLEAR-GAP: {len(distinct)}; DIFFERENT GROUPINGS: {len(disagree)}")
    for title, group in (("CLOSE VALUES / ONE GROUP", close),
                         ("OBVIOUS GAPS", distinct),
                         ("AMBIGUOUS / TWO METHODS DISAGREE", disagree)):
        print(f"\n--- {title} ---")
        if not group:
            print("  (none)")
        for case in group[:example_count]:
            display(case)
    if len(disagree) > example_count:
        print(f"  ... {len(disagree)-example_count} other disagreements")
    return {
        "class": class_label(path),
        "scenarios": len(cases),
        "one_group": len(close),
        "disagreements": len(disagree),
        "distribution": distribution,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--inputs", nargs="+", type=Path, default=list(DEFAULT_INPUTS),
        metavar="CSV",
        help="CSV for graph classes; default: triangular, layered, random",
    )
    parser.add_argument("--k-percent", type=float, default=3.0)
    parser.add_argument(
        "--examples", type=int, default=2,
        help="Example scenarios per category per graph class",
    )
    args = parser.parse_args()
    if not 0 < args.k_percent <= 100 or args.examples < 0:
        parser.error("k-percent must be in (0,100] and examples must be >=0")

    missing = [path for path in args.inputs if not path.is_file()]
    if missing:
        parser.error(
            "CSV not found: " + ", ".join(map(str, missing))
            + ". Generate the random graph experiments first, or pass only "
              "the existing CSVs with --inputs."
        )

    summary = [run(path, args.k_percent, args.examples) for path in args.inputs]
    print(f"\n{'=' * 80}\nSUMMARY / СВОДКА")
    for item in summary:
        groups = ", ".join(
            f"G{count}={frequency}"
            for count, frequency in sorted(item["distribution"].items())
        )
        print(
            f"{item['class']}: {item['scenarios']} scenarios, "
            f"one group: {item['one_group']}, "
            f"methods disagree: {item['disagreements']}, "
            f"groups: {groups}"
        )
    print(f"TOTAL: {sum(item['scenarios'] for item in summary)} scenarios")


if __name__ == "__main__":
    main()
