# Sidecar for packet-level checks of the local node (Phase 5 follow-up, experiment 1):
# run with --net container:<local container> to share its network namespace.
#   tcpdump : capture the uplink of each task
#   ss -tin : cwnd / rtt / rto of the agent's connections to the edge servers
FROM alpine:3.20
RUN apk add --no-cache tcpdump iproute2
