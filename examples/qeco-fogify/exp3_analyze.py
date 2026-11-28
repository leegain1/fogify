"""Experiment 3 analysis: S4 (dynamic conditions) with 256 KB, compared with the 1 KB S4 of Phase 5.

    docker exec -w /home/jovyan/examples/qeco-fogify fogemulator-ui-1 python exp3_analyze.py
"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

import driver as dr
from phase5 import S4_TIMELINE
from phase5_analyze import COLORS, ORDER

R = "results"


def segments(path):
    df = pd.read_csv(path)
    df = df[df.status == "ok"].copy()
    df["decide_ms"] = df.decide_ms.fillna(0)
    df["k"] = df.groupby(["policy", "segment"]).cumcount()
    fx = df[df.policy.isin(dr.FIXED)].pivot_table(index=["segment", "k"], columns="policy", values="tct_ms").dropna()
    opt = fx.min(axis=1)
    rows = []
    for p, g in df.groupby("policy"):
        g = g.set_index(["segment", "k"])
        k = g.index.intersection(opt.index)
        d = (g.loc[k, "tct_ms"] - opt.loc[k]).groupby(level=0).mean()
        e = (g.loc[k, "tct_ms"] + g.loc[k, "decide_ms"] - opt.loc[k]).groupby(level=0).mean()
        loc = (g.action == 0).groupby(level=0).mean()
        for sgm in d.index:
            rows.append({"policy": p, "segment": sgm, "regret": d[sgm], "regret_e2e": e[sgm],
                         "share_local": loc.get(sgm), "tct_mean": g.loc[sgm, "tct_ms"].mean()})
    return df, pd.DataFrame(rows)


def main():
    df, seg = segments(f"{R}/E3_s4_256.csv")
    _, seg1 = segments(f"{R}/P5_s4.csv")
    seg.round(2).to_csv(f"{R}/E3_s4_256_segments.csv", index=False)
    tot = pd.DataFrame({"256KB": seg.groupby("policy").regret.mean(),
                        "256KB + decide": seg.groupby("policy").regret_e2e.mean(),
                        "1KB (Phase 5)": seg1.groupby("policy").regret.mean()}).reindex(ORDER).dropna(how="all").round(1)
    tot.to_csv(f"{R}/E3_s4_256_regret.csv")
    print(tot.to_string())
    piv = seg.pivot_table(index="policy", columns="segment", values="regret").reindex(ORDER).dropna(how="all").round(1)
    print(piv.to_string())
    print(seg.pivot_table(index="policy", columns="segment", values="share_local").reindex(ORDER).dropna(how="all").round(2).to_string())

    fig, ax = plt.subplots(2, 1, figsize=(12, 8))
    for p in ORDER:
        g = df[df.policy == p]
        if len(g):
            ax[0].plot(g.t_s, g.tct_ms.rolling(5, min_periods=1).median(), color=COLORS[p], label=p,
                       lw=2 if p in ("QECO-net+", "Model-Greedy") else 1)
    starts = df.groupby("segment").t_s.min()
    for i, (a, b) in enumerate(S4_TIMELINE):
        x0 = starts.get(i, 0)
        ax[0].axvline(x0, color="k", lw=0.5)
        ax[0].text(x0 + 1, ax[0].get_ylim()[1], f"E1 {a[0]}ms/{a[1]}M/{a[2]}%\nE2 {b[0]}ms", fontsize=7, va="top")
    ax[0].set_yscale("log"); ax[0].set_ylabel("TCT (ms), rolling median of 5"); ax[0].set_xlabel("time (s)")
    ax[0].set_title("S4, 256 KB (TCP slow start after idle ON)"); ax[0].legend(fontsize=7, ncol=3); ax[0].grid(alpha=0.3)
    t = tot.drop("Offline-Opt", errors="ignore")
    y = range(len(t))
    ax[1].barh([i - 0.2 for i in y], t["1KB (Phase 5)"], 0.4, label="1 KB (Phase 5)", color="tab:gray")
    ax[1].barh([i + 0.2 for i in y], t["256KB"], 0.4, label="256 KB", color="tab:blue")
    ax[1].set_yticks(list(y)); ax[1].set_yticklabels(t.index, fontsize=8); ax[1].invert_yaxis(); ax[1].set_xscale("symlog")
    ax[1].set_xlabel("S4 mean regret vs Offline-Opt over 6 segments (ms)"); ax[1].legend(); ax[1].grid(axis="x", alpha=0.3)
    plt.tight_layout(); plt.savefig(f"{R}/E3_s4_256.png", dpi=110)


if __name__ == "__main__":
    main()
