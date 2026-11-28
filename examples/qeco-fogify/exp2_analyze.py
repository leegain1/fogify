"""Experiment 2 analysis (QECO seeds on Fogify) + decision time and confidence intervals.

  regret per seed: policy mean TCT - Offline-Opt mean TCT (Offline-Opt from the fixed policies run
                   in the same session), averaged over conditions; then mean +- std over seeds.
  E2E            : the same with the policy decision time added to every task (decide_ms).
  95% CI         : bootstrap over tasks (paired with Offline-Opt by task number within a condition).

    docker exec -w /home/jovyan/examples/qeco-fogify fogemulator-ui-1 python exp2_analyze.py
"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import driver as dr

R = "results"
RNG = np.random.default_rng(0)


def with_opt(df):
    df = df[df.status == "ok"].copy()
    df["decide_ms"] = df.decide_ms.fillna(0)
    return pd.concat([df, dr.offline_opt(df).assign(decide_ms=0.0)], ignore_index=True)


def paired_diffs(df, policy, e2e=False):
    """Per condition label: task-level TCT(policy) - TCT(Offline-Opt), matched by task number."""
    out = {}
    for label, g in df.groupby("label"):
        p = g[g.policy == policy].set_index("task")
        o = g[g.policy == "Offline-Opt"].set_index("task")
        k = p.index.intersection(o.index)
        if len(k):
            d = p.loc[k, "tct_ms"] - o.loc[k, "tct_ms"]
            out[label] = (d + p.loc[k, "decide_ms"]).values if e2e else d.values
    return out


def boot_ci(diffs_by_label, n=2000):
    """Mean over conditions of the mean paired difference, with a 95% bootstrap CI (tasks resampled
    within each condition)."""
    arrs = list(diffs_by_label.values())
    point = np.mean([a.mean() for a in arrs])
    bs = [np.mean([RNG.choice(a, a.size).mean() for a in arrs]) for _ in range(n)]
    return point, np.percentile(bs, 2.5), np.percentile(bs, 97.5)


def regret_table(df, policies, groups):
    rows = []
    for gname, sel in groups.items():
        d = df[sel(df)]
        for p in policies:
            for e2e in (False, True):
                diffs = paired_diffs(d, p, e2e)
                if not diffs:
                    continue
                m, lo, hi = boot_ci(diffs)
                rows.append({"group": gname, "policy": p, "e2e": e2e, "regret": m, "ci_lo": lo, "ci_hi": hi})
    return pd.DataFrame(rows).round(2)


def main():
    # --- experiment 2: seeds, S1-S3 1 KB (13 conditions)
    e2 = with_opt(pd.read_csv(f"{R}/E2_seeds_runs.csv"))
    seeds = [p for p in e2.policy.unique() if p.startswith("QECO")]
    pols = list(dr.FIXED) + sorted(seeds)
    groups = {"S1-S3": lambda d: d.label.notna(), "S1": lambda d: d.scenario == "S1",
              "S2": lambda d: d.scenario == "S2", "S3": lambda d: d.scenario == "S3"}
    t = regret_table(e2, pols, groups)
    t.to_csv(f"{R}/E2_seeds_regret.csv", index=False)
    # mean +- std over seeds
    t["variant"] = t.policy.str.replace(r" s\d$", "", regex=True)
    q = t[t.policy.str.startswith("QECO")]
    agg = q.groupby(["group", "e2e", "variant"]).regret.agg(["mean", "std", "min", "max"]).round(2)
    agg.to_csv(f"{R}/E2_seeds_summary.csv")
    print(t[~t.e2e].pivot_table(index="policy", columns="group", values="regret").round(2).to_string())
    print(agg.to_string())

    # --- S4 with seeds (1 KB): segment Offline-Opt from the fixed runs of this session
    s4 = pd.read_csv(f"{R}/E2_seeds_s4.csv")
    s4 = s4[s4.status == "ok"].copy()
    s4["decide_ms"] = s4.decide_ms.fillna(0)
    s4["k"] = s4.groupby(["policy", "segment"]).cumcount()
    fx = s4[s4.policy.isin(dr.FIXED)].pivot_table(index=["segment", "k"], columns="policy", values="tct_ms").dropna()
    opt = fx.min(axis=1)
    rows = []
    for p, g in s4.groupby("policy"):
        g = g.set_index(["segment", "k"])
        k = g.index.intersection(opt.index)
        for e2e in (False, True):
            d = g.loc[k, "tct_ms"] - opt.loc[k] + (g.loc[k, "decide_ms"] if e2e else 0)
            seg = d.groupby(level=0).mean().mean()
            rows.append({"policy": p, "e2e": e2e, "regret": round(seg, 2)})
    s4t = pd.DataFrame(rows)
    s4t["variant"] = s4t.policy.str.replace(r" s\d$", "", regex=True)
    s4t.to_csv(f"{R}/E2_seeds_s4_regret.csv", index=False)
    s4agg = s4t[s4t.policy.str.startswith("QECO")].groupby(["e2e", "variant"]).regret.agg(["mean", "std"]).round(2)
    s4agg.to_csv(f"{R}/E2_seeds_s4_summary.csv")
    print(s4t.pivot_table(index="policy", columns="e2e", values="regret").to_string())
    print(s4agg.to_string())

    # --- decision time and CI on the Phase 5 main run (1 KB, all policies)
    p5 = with_opt(pd.read_csv(f"{R}/P5_runs.csv"))
    p5 = p5[p5.payload_kb == 1]
    p5pols = [p for p in p5.policy.unique() if p != "Offline-Opt"]
    t5 = regret_table(p5, p5pols, {"S1-S3 1KB": lambda d: d.label.notna()})
    t5.to_csv(f"{R}/P5_regret_ci_e2e.csv", index=False)
    print(t5.to_string(index=False))

    fig, ax = plt.subplots(figsize=(8, 4.5))
    for i, e2e in enumerate((False, True)):
        g = q[(q.group == "S1-S3") & (q.e2e == e2e)]
        ax.scatter(g.regret, [v + (0.1 if e2e else -0.1) for v in g.variant.map({"QECO-net": 0, "QECO-net+": 1})],
                   label="+ decision time" if e2e else "TCT only", marker="o" if not e2e else "x")
    f = t[(t.group == "S1-S3") & (~t.e2e) & (t.policy.isin(dr.FIXED))]
    ax.set_yticks([0, 1]); ax.set_yticklabels(["QECO-net", "QECO-net+"])
    ax.set_xlabel("mean regret vs Offline-Opt, S1-S3 1 KB (ms), one point per seed")
    ax.grid(alpha=0.3); ax.legend()
    plt.tight_layout(); plt.savefig(f"{R}/E2_seeds.png", dpi=110)


if __name__ == "__main__":
    main()
