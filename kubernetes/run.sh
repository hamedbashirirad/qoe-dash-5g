#!/usr/bin/env bash
# Runs the DASH QoE experiment on Kubernetes (tested on single-node k0s).
#
#   ./kubernetes/run.sh                 # BBA and Logistic in parallel
#   ./kubernetes/run.sh bba             # only BBA
#
# Override the kubectl command if you are not on k0s:
#   KUBECTL=kubectl ./kubernetes/run.sh
set -euo pipefail

KUBECTL="${KUBECTL:-sudo k0s kubectl}"
NS="dash-experiment"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(dirname "$HERE")"
OUT="$ROOT/results/k8s"
ALGOS=("$@")
if [ ${#ALGOS[@]} -eq 0 ]; then ALGOS=(bba logistic); fi

echo "[1/6] Namespace"
$KUBECTL apply -f "$HERE/namespace.yaml"

echo "[2/6] ConfigMaps (Caddyfile + client script)"
$KUBECTL apply -f "$HERE/configmap-caddy.yaml"
$KUBECTL create configmap dash-scripts \
  --from-file=dash_client.py="$ROOT/client/dash_client.py" \
  -n "$NS" --dry-run=client -o yaml | $KUBECTL apply -f -

echo "[3/6] Caddy Deployment + Service"
$KUBECTL apply -f "$HERE/deployment-caddy.yaml"
$KUBECTL apply -f "$HERE/service-caddy.yaml"
$KUBECTL wait --for=condition=available deployment/caddy-dep -n "$NS" --timeout=120s

echo "[4/6] Launching jobs: ${ALGOS[*]}"
for algo in "${ALGOS[@]}"; do
  $KUBECTL delete job "${algo}-job" -n "$NS" --ignore-not-found
  sed "s/ALGO/${algo}/g" "$HERE/job-template.yaml" | $KUBECTL apply -f -
done

echo "[5/6] Waiting for jobs to complete"
for algo in "${ALGOS[@]}"; do
  $KUBECTL wait --for=condition=complete "job/${algo}-job" -n "$NS" --timeout=600s
done

echo "[6/6] Extracting CSV results from pod logs"
mkdir -p "$OUT"
for algo in "${ALGOS[@]}"; do
  $KUBECTL logs "job/${algo}-job" -c dash-client -n "$NS" \
    | sed -n '/=== CSV START ===/,/=== CSV END ===/p' \
    | grep -v '===' > "$OUT/${algo}.csv"
  echo "  $OUT/${algo}.csv ($(($(wc -l < "$OUT/${algo}.csv") - 1)) segments)"
done

CSVS=""
for algo in "${ALGOS[@]}"; do CSVS+=" results/k8s/${algo}.csv"; done
echo "Done. Plot with:"
echo "  python3 tools/plot_results.py${CSVS} -o results/k8s/results.png"
