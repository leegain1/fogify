"""Experiments 2 and 3 (RQ3), same machinery as phase5.py.

  seeds : QECO-net and QECO-net+ with all three training seeds (s0, s1, s2) on Fogify, plus the
          fixed policies for Offline-Opt in the same session. 1 KB, S1-S3 (S3 loads 0-90%) and S4.
          QECO-orig is left out: its three seeds converged to the same rule in the simulator.
  s4_256: S4 (dynamic conditions) with 256 KB, all 10 policies, TCP slow start after idle on (default).

    docker exec -w /home/jovyan/examples/qeco-fogify fogemulator-ui-1 python exp23.py seeds|s4_256
"""
import subprocess
import sys

import driver as dr
import phase5 as p5

SEED_MODELS = {f"{name} s{s}": (v, f"P35_{v}_s{s}")
               for v, name in (("net", "QECO-net"), ("netplus", "QECO-net+")) for s in range(3)}


def run(models, policies, static=True, s4_kb=None):
    dr.start_policy_server(models)
    bed = dr.Testbed()
    bed.up()
    try:
        if static:
            p5.run_static(bed, policies)
        if s4_kb:
            p5.run_s4(bed, policies, kb=s4_kb)
    finally:
        try:
            p5.stop_stress()
        except Exception as ex:
            print("stop_stress:", ex)
        bed.down()
        subprocess.run(["docker", "rm", "-f", "qeco-policy"], capture_output=True)


def main():
    what = sys.argv[1]
    if what == "seeds":
        p5.S3_LOADS = (0, 30, 60, 80, 90)
        p5.PAYLOADS = (1,)
        p5.OUT = "results/E2_seeds_runs.csv"
        p5.OUT_S4 = "results/E2_seeds_s4.csv"
        run(SEED_MODELS, list(dr.FIXED) + list(SEED_MODELS), static=True, s4_kb=1)
    elif what == "s4_256":
        p5.OUT_S4 = "results/E3_s4_256.csv"
        m = p5.models()
        run(m, list(dr.RULES) + list(m), static=False, s4_kb=256)


if __name__ == "__main__":
    main()
