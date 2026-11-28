"""Experiment 1 (RQ1): task gap x TCP slow start after idle, 256 KB, with packet-level checks.

  ss   : tcp_slow_start_after_idle = 1 (default, docker-compose.yaml) / 0 (docker-compose-noss.yaml)
  RTT  : edge-server-1 105 / 205 ms
  gap  : fixed idle time between the end of a task and the start of the next one, 0 / 200 / 1000 ms
  n    : 30 tasks per condition (+5 warm-up tasks, dropped)
  local: Always-Local once per gap (no TCP involved), in the ss=1 deployment

Hypothesis: Linux resets cwnd only when the connection was idle longer than the RTO
(about RTT + 200 ms). So with ss=1 there is no penalty at gap 0, a penalty at gap 1000, and at
gap 200 only when 200 ms > RTO (not the case for RTT >= 105, RTO >= ~300 ms).

Unlike phase5.py the observer thread (RTT /probe every 0.5 s) is stopped: the probe reuses the
same keep-alive connection and would cap the idle time at 0.5 s.

Per task: `ss -tin` right before the task (cwnd, rto, lastsnd = idle time of the connection),
and a tcpdump capture (headers only) from which the number of send rounds is counted.

    docker exec -w /home/jovyan/examples/qeco-fogify fogemulator-ui-1 python exp1_gap_ss.py
"""
import os
import re
import subprocess
import time

import pandas as pd

import driver as dr
import testbed as tb

OUT = "results/E1_gap_ss.csv"
HOST_DIR = os.environ.get("QECO_HOST_DIR", "/home/user/fogify/examples/qeco-fogify")
CAP_DIR = "results/E1_pcap"           # pcaps are not committed (see .gitignore)
RTTS, GAPS, N, WARMUP, KB = (105, 205), (0, 200, 1000), 30, 5, 256


def sidecar(local, name, pcap):
    subprocess.run(["docker", "rm", "-f", name], capture_output=True)
    subprocess.run(["docker", "run", "-d", "--name", name, "--net", f"container:{local}",
                    "--cap-add", "NET_ADMIN", "--cap-add", "NET_RAW", "-v", f"{HOST_DIR}/{CAP_DIR}:/cap",
                    "qeco-netcap:0.1", "tcpdump", "-i", "any", "-s", "96", "-U", "-w", f"/cap/{pcap}",
                    "tcp port 8080"], check=True, capture_output=True)
    time.sleep(2)


def ss_probe(name, ip=None):
    """cwnd, rto, rtt, lastsnd of the agent's established connection(s) to port 8080. Only
    edge-server-1 is used in this experiment and the observer is off, so that is the one
    (the service name may resolve to a swarm VIP, so filter by port, not by IP)."""
    out = subprocess.run(["docker", "exec", name, "ss", "-tin", "state", "established", "( dport = :8080 )"],
                         capture_output=True, text=True).stdout
    # one block per connection (edge-server-2's idle one from deploy time is also there):
    # take the connection used most recently = edge-server-1
    conns = []
    for blk in re.split(r"\n(?=ESTAB|\S)", out):
        if "cwnd:" not in blk:
            continue
        v = {}
        for k, pat in (("cwnd", r"cwnd:(\d+)"), ("rto_ms", r"rto:([\d.]+)"), ("srtt_ms", r"rtt:([\d.]+)/"),
                       ("lastsnd_ms", r"lastsnd:(\d+)")):
            m = re.search(pat, blk)
            v[k] = float(m.group(1)) if m else None
        conns.append(v)
    vals = min(conns, key=lambda v: v["lastsnd_ms"] if v["lastsnd_ms"] is not None else 1e12) if conns else \
        {"cwnd": None, "rto_ms": None, "srtt_ms": None, "lastsnd_ms": None}
    vals["n_conn"] = len(conns)
    return vals


def edge_ip(edge="edge-server-1", net="edge-server-net-1"):
    return subprocess.run(["docker", "inspect", "-f", f'{{{{(index .NetworkSettings.Networks "{net}").IPAddress}}}}',
                           tb.container(edge)], capture_output=True, text=True).stdout.strip()


def run_block(bed, target, gap_ms, cap, ip, label, ss_on, rtt):
    rows = []
    for k in range(N + WARMUP):
        time.sleep(gap_ms / 1000)
        pre = ss_probe(cap, ip) if target == "edge1" else {}
        r = bed.run(target, 1_000_000, KB * 1024)
        if k < WARMUP:
            continue
        rows.append({"ss": int(ss_on), "rtt_set": rtt, "gap_ms": gap_ms, "target": target, "task": k - WARMUP,
                     "label": label, "ts_unix_ms": r["ts_unix_ms"], "tct_ms": r["tct_ms"],
                     "server_compute_ms": r.get("server_compute_ms"), "status": r["status"], **pre})
    return rows


def deployment(ss_on):
    os.environ["QECO_COMPOSE"] = "docker-compose.yaml" if ss_on else "docker-compose-noss.yaml"
    bed = dr.Testbed()
    bed.up()
    bed._stop.set()                 # no /probe traffic on the measured connection
    time.sleep(1)
    local = tb.container("local")
    val = subprocess.run(["docker", "exec", local, "cat", "/proc/sys/net/ipv4/tcp_slow_start_after_idle"],
                         capture_output=True, text=True).stdout.strip()
    print("deployed, tcp_slow_start_after_idle =", val, flush=True)
    cap = "e1cap"
    sidecar(local, cap, f"ss{int(ss_on)}.pcap")
    ip = edge_ip()
    rows = []
    try:
        for rtt in RTTS:
            bed.set_link("edge-server-1", rtt_ms=rtt, bw_mbit=100)
            time.sleep(2)
            for gap in GAPS:
                rows += run_block(bed, "edge1", gap, cap, ip, f"ss{int(ss_on)}|rtt{rtt}|gap{gap}", ss_on, rtt)
                print("ss", int(ss_on), "rtt", rtt, "gap", gap, "done", flush=True)
        if ss_on:
            for gap in GAPS:
                rows += run_block(bed, "local", gap, cap, ip, f"local|gap{gap}", ss_on, None)
                print("local gap", gap, "done", flush=True)
    finally:
        subprocess.run(["docker", "rm", "-f", cap], capture_output=True)
        tb.fogify.undeploy()
        for _ in range(60):     # wait until the services are gone before the next deploy
            if not subprocess.run(["docker", "ps", "-qf", "name=fogify_"], capture_output=True, text=True).stdout.strip():
                break
            time.sleep(2)
    return rows, ip


def main():
    os.makedirs(CAP_DIR, exist_ok=True)
    rows, ips = [], {}
    for ss_on in (True, False):
        r, ip = deployment(ss_on)
        rows += r
        ips[int(ss_on)] = ip
    df = pd.DataFrame(rows)
    df["edge_ip"] = df.ss.map(ips)
    df.to_csv(OUT, index=False)
    print(df.groupby(["target", "ss", "rtt_set", "gap_ms"]).agg(
        tct_mean=("tct_ms", "mean"), p50=("tct_ms", "median"), p95=("tct_ms", lambda x: x.quantile(0.95)),
        cwnd=("cwnd", "median"), rto=("rto_ms", "median"), lastsnd=("lastsnd_ms", "median"),
        errors=("status", lambda s: (s != "ok").sum())).round(1).to_string())


if __name__ == "__main__":
    main()
