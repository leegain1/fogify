"""Experiment 1 analysis: TCT vs task gap with TCP slow start after idle on / off, idle time vs
RTO from `ss`, and the number of send rounds per task counted in the packet capture.

    docker exec -w /home/jovyan/examples/qeco-fogify fogemulator-ui-1 python exp1_analyze.py
"""
import os
import re
import subprocess

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import driver  # noqa: F401,E402  (puts qeco_sim on sys.path)
from testbed_model import edge_tct_ms  # noqa: E402

R = "results"
HOST_DIR = os.environ.get("QECO_HOST_DIR", "/home/user/fogify/examples/qeco-fogify")
LINE = re.compile(r"^(\d+\.\d+) .*? > ([\d.]+)\.8080: .*?length (\d+)")


def packets(pcap):
    """(time_s, dst_ip, length) of data packets sent to port 8080."""
    out = subprocess.run(["docker", "run", "--rm", "--cpuset-cpus", "0-5", "-v", f"{HOST_DIR}/{R}/E1_pcap:/cap", "qeco-netcap:0.1",
                          "tcpdump", "-tt", "-n", "-r", f"/cap/{pcap}", "tcp dst port 8080"],
                         capture_output=True, text=True).stdout
    rows = []
    for l in out.splitlines():
        m = LINE.search(l)
        if m and int(m.group(3)) > 0:
            rows.append((float(m.group(1)), m.group(2), int(m.group(3))))
    return pd.DataFrame(rows, columns=["t", "dst", "len"])


def rounds(pk, t0, t1, rtt_ms):
    """Number of send rounds (bursts separated by more than half an RTT) in [t0, t1]."""
    p = pk[(pk.t >= t0) & (pk.t <= t1)].sort_values("t")
    if p.empty:
        return np.nan, 0
    gaps = np.diff(p.t.values) * 1000
    return 1 + int((gaps > rtt_ms / 2).sum()), int(p.len.sum())


def main():
    df = pd.read_csv(f"{R}/E1_gap_ss.csv")
    df = df[df.status == "ok"].copy()
    e = df[df.target == "edge1"].copy()
    caps = {ss: packets(f"ss{ss}.pcap") for ss in (0, 1)}
    rr = [rounds(caps[r.ss], r.ts_unix_ms / 1000 - 0.002, (r.ts_unix_ms + r.tct_ms) / 1000, r.rtt_set)
          for r in e.itertuples()]
    e["send_rounds"] = [x[0] for x in rr]
    e["bytes_sent"] = [x[1] for x in rr]
    e["idle_gt_rto"] = e.lastsnd_ms > e.rto_ms
    e["formula_ms"] = [edge_tct_ms(1_000_000, 256, r + 0.5, 100, 0) for r in e.rtt_set]
    e.to_csv(f"{R}/E1_gap_ss_tasks.csv", index=False)

    s = e.groupby(["ss", "rtt_set", "gap_ms"]).agg(
        tct_mean=("tct_ms", "mean"), tct_p50=("tct_ms", "median"), tct_p95=("tct_ms", lambda x: x.quantile(0.95)),
        formula=("formula_ms", "first"), idle_ms=("lastsnd_ms", "median"), rto_ms=("rto_ms", "median"),
        idle_gt_rto=("idle_gt_rto", "mean"), cwnd_before=("cwnd", "median"),
        send_rounds=("send_rounds", "median"), n=("tct_ms", "size")).round(1).reset_index()
    loc = df[df.target == "local"].groupby("gap_ms").tct_ms.agg(["mean", "median", lambda x: x.quantile(0.95)])
    loc.columns = ["local_mean", "local_p50", "local_p95"]
    s = s.join(loc.round(1), on="gap_ms")
    s.to_csv(f"{R}/E1_summary.csv", index=False)
    print(s.to_string(index=False))

    # does "idle > RTO" explain the slow tasks? (ss=1 only)
    on = e[e.ss == 1]
    t = on.groupby("idle_gt_rto").agg(tct_mean=("tct_ms", "mean"), rounds=("send_rounds", "median"),
                                      n=("tct_ms", "size")).round(1)
    t.to_csv(f"{R}/E1_idle_vs_rto.csv")
    print("slow start after idle ON: idle > RTO ?\n", t.to_string())

    fig, ax = plt.subplots(1, 2, figsize=(12, 4.5))
    for rtt, mk in ((105, "o"), (205, "s")):
        for ss, ls in ((1, "-"), (0, "--")):
            g = s[(s.rtt_set == rtt) & (s.ss == ss)]
            ax[0].errorbar(g.gap_ms, g.tct_p50, yerr=[g.tct_p50 - g.tct_p50, g.tct_p95 - g.tct_p50], ls=ls,
                           marker=mk, capsize=3, label=f"edge server, RTT {rtt}, slow start {'ON' if ss else 'OFF'}")
        ax[0].axhline(s[s.rtt_set == rtt].formula.iloc[0], color="gray", lw=0.8, ls=":")
    g = s.drop_duplicates("gap_ms")
    ax[0].plot(g.gap_ms, g.local_p50, "k^-", label="local")
    ax[0].set_xlabel("idle gap between tasks (ms)"); ax[0].set_ylabel("TCT p50 (bar to p95), ms")
    ax[0].set_title("256 KB: TCT vs task gap (dotted: formula)"); ax[0].legend(fontsize=7); ax[0].grid(alpha=0.3)
    for ss, c in ((1, "tab:red"), (0, "tab:blue")):
        g = e[e.ss == ss]
        ax[1].scatter(g.lastsnd_ms / g.rto_ms, g.send_rounds + (0.08 if ss else -0.08), s=10, c=c, alpha=0.5,
                      label=f"slow start {'ON' if ss else 'OFF'}")
    ax[1].axvline(1, color="k", lw=1, ls=":")
    ax[1].set_xscale("log"); ax[1].set_xlabel("idle time / RTO (from ss before the task)")
    ax[1].set_ylabel("send rounds in the upload (pcap)"); ax[1].set_title("idle > RTO -> cwnd restart -> more rounds")
    ax[1].legend(fontsize=8); ax[1].grid(alpha=0.3)
    plt.tight_layout(); plt.savefig(f"{R}/E1_gap_ss.png", dpi=110)


if __name__ == "__main__":
    main()
