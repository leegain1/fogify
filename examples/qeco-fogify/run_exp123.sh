#!/bin/sh
# Runs experiments 1-3 (Phase 5 follow-up) one after another once the CPU is fixed.
#   sh run_exp123.sh      (from examples/qeco-fogify)
cd "$(dirname "$0")" || exit 1
until grep -q performance /sys/devices/system/cpu/cpu8/cpufreq/scaling_governor; do sleep 5; done
UI="docker exec -w /home/jovyan/examples/qeco-fogify fogemulator-ui-1"
wait_clean() { until [ "$(docker ps -qf name=fogify_ | wc -l)" -eq 0 ]; do sleep 2; done; }
fix_owner() { docker exec -u root fogemulator-ui-1 chown -R 1000:1000 /home/jovyan/examples/qeco-fogify; }
echo "start $(date +%T)"
wait_clean; $UI python exp1_gap_ss.py > results/E1.log 2>&1; echo "exp1 exit $? $(date +%T)"; fix_owner
wait_clean; $UI python exp23.py seeds > results/E2.log 2>&1; echo "exp2 exit $? $(date +%T)"; fix_owner
wait_clean; $UI python exp23.py s4_256 > results/E3.log 2>&1; echo "exp3 exit $? $(date +%T)"; fix_owner
