"""Charts + CSV for the capture scenario sweep (owner 2026-12-05).

Reads /tmp/capture_sweep/*.pkl (см. capture_scenarios.py), рисует кривые
загрузки звёзд/флота по времени и сохраняет CSV результатов в download/.
"""

from __future__ import annotations

import csv
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, "/home/z/my-project/von/scripts")
from capture_scenarios import load_state, scenario_list, visited_union  # noqa: E402

OUT = "/home/z/my-project/download"


def main() -> int:
    scs = []
    for sc in scenario_list():
        st = load_state(sc.id)
        if st is None:
            continue
        sim = st["sim"]
        scs.append((sc, st, len(visited_union(sim))))
    if not scs:
        print("no states found")
        return 1

    # CSV: одна строка на сценарий.
    with open(f"{OUT}/von_capture_sweep.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow([
            "scenario", "seed", "probes", "start", "fleet_cap", "rich", "bot",
            "years", "visited_of_10", "ships", "wall_s", "arrivals",
        ])
        for sc, st, nv in scs:
            sim = st["sim"]
            arr = ";".join(f"{k}@{round(v)}" for k, v in sorted(st["arrivals"].items(), key=lambda kv: kv[1]))
            w.writerow([
                sc.id, sc.seed, sc.probes, sc.start, sc.fleet_cap, sc.rich, sc.bot,
                round(sim.years), nv, len(sim.ships), round(st.get("wall_s", 0)), arr,
            ])

    # Chart 1: visited stars vs time (long runs have history, recon does too).
    fig, ax = plt.subplots(figsize=(9, 5.2), constrained_layout=True)
    long_ids = ["base-3-42", "base-6-42", "rich-3-42", "fleet48-rich-3-42"]
    for sc, st, nv in scs:
        if sc.id not in long_ids:
            continue
        hist = st["history"]
        if not hist:
            continue
        years = [p[0] for p in hist]
        vis = [p[1] for p in hist]
        ax.plot(years, vis, marker="o", ms=3, lw=1.6, label=sc.id)
    for sc, st, nv in scs:
        if sc.id in long_ids or not st["history"]:
            continue
        y0, v0 = st["history"][0][0], st["history"][0][1]
        y1 = st["sim"].years
        ax.plot([y0, y1], [v0, nv], lw=1.0, ls=":", alpha=0.7)
    ax.axhline(10, color="0.2", lw=0.8, ls="--")
    ax.text(2000, 10.15, "все 10 звёзд (захват)", fontsize=9, color="0.2")
    ax.set_xlabel("Годы симуляции")
    ax.set_ylabel("Звёзд в visited-объединении флота")
    ax.set_title(
        "Экспансия после снятия блокировок (2026-12-05): пионер в транзите;\n"
        "крейсерская 30 км/с -> прибытие к соседней звезде ~44 тыс. лет (физика)"
    )
    ax.set_ylim(0.5, 10.8)
    ax.grid(alpha=0.25)
    ax.legend(fontsize=9, loc="upper left")
    fig.savefig(f"{OUT}/von_capture_curves.png", dpi=130)
    plt.close(fig)

    # Chart 2: fleet size vs time (после разморозки флот жив: добыча,
    # стройки, фабрикация роверов, перелёты внутри системы).
    fig, ax = plt.subplots(figsize=(9, 5.2), constrained_layout=True)
    for sc, st, nv in scs:
        hist = st["history"]
        if not hist:
            continue
        ax.plot([p[0] for p in hist], [p[2] for p in hist], lw=1.4, label=sc.id)
    ax.set_xlabel("Годы симуляции")
    ax.set_ylabel("Кораблей во флоте")
    ax.set_title(
        "Флот после снятия блокировок: разморозка (роверы не гибнут от варп-ночи,\n"
        "фабрикация из склада/обломков, ISRU трюм->бак) — рост и перелёты идут"
    )
    ax.grid(alpha=0.25)
    ax.legend(fontsize=8, ncol=2, loc="upper left")
    fig.savefig(f"{OUT}/von_fleet_growth.png", dpi=130)
    plt.close(fig)

    print("saved: von_capture_sweep.csv, von_capture_curves.png, von_fleet_growth.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
