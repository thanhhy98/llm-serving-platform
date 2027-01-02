# Local operational runbook

Commands assume Git Bash, Windows 11, Docker Desktop, an activated Python
environment, and the repository root. Confirm the context first; do not apply
or delete workloads against an unrelated cluster.

## Start-of-session checks

```bash
kubectl config current-context
kubectl --context docker-desktop get nodes
kubectl --context docker-desktop -n llm-serving get deployments,statefulsets,pods,svc,pvc,hpa
ollama list
ollama ps
```

Expected for the verified Week 14 layout: 3 ready gateway replicas, one each of
retrieval, Redis, Qdrant, Prometheus, Grafana, Jaeger and OTel Collector.
The two PVCs should be Bound. Ollama ps can be empty after the model unloads.
Keep the host server available. For fresh deployment, follow the README.

## Local access

Use separate terminals for each forward. A port-forward can exit when the
selected pod is replaced; restart the forward if the connection drops.

```bash
kubectl --context docker-desktop -n llm-serving port-forward svc/gateway 8000:8000
kubectl --context docker-desktop -n llm-serving port-forward svc/qdrant 16333:6333
kubectl --context docker-desktop -n llm-serving port-forward svc/prometheus 19090:9090
kubectl --context docker-desktop -n llm-serving port-forward svc/grafana 13000:3000
kubectl --context docker-desktop -n llm-serving port-forward svc/jaeger 16686:16686
```

Check /health, /ready and an actual inference call; readiness does not prove
every downstream dependency works.

```bash
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/ready
curl -sS -i http://127.0.0.1:8000/ask -H 'Content-Type: application/json' -d '{"question":"Why is load shedding important?"}'
```

## Error triage

| Symptom | First check |
| --- | --- |
| Connection refused on host port 8000 | Port-forward running; gateway ready |
| 422 | Request body and validation fields |
| 429 | Global rate budget; Retry-After |
| 503 busy | Shared inference slot occupied |
| 503 limiter unavailable | Redis readiness, Service and gateway logs |
| 503 missing collection | Retrieval logs and Qdrant collection |
| 502 | Upstream transport or error response; gateway and retrieval logs |
| 504 | Upstream timeout; trace and stage durations |
| Prometheus targets missing | Discovery relabels, RBAC, pod ports and configuration |
| Grafana empty graph | Time range, scrape health, no recent samples, query aggregation |

```bash
kubectl --context docker-desktop -n llm-serving logs deployment/gateway --all-pods=true --prefix=true --tail=50
kubectl --context docker-desktop -n llm-serving logs deployment/retrieval --tail=50
kubectl --context docker-desktop -n llm-serving logs deployment/prometheus --tail=50
kubectl --context docker-desktop -n llm-serving exec deployment/redis -- redis-cli PING
kubectl --context docker-desktop -n llm-serving exec deployment/redis -- redis-cli ZCARD llm:rate_limit:global
kubectl --context docker-desktop -n llm-serving exec deployment/redis -- redis-cli TTL llm:concurrency:global
```

Do not manually delete an active lock or flush Redis to make a test pass.
With no traffic, wait for normal expiration. A TTL of -2 means the key is absent.

## Prometheus and Grafana

Both queries should return 3 for the three verified gateway pods:

```promql
count(up{job="gateway"})
sum(up{job="gateway"})
```

Check the retrieval job separately (expected 1 if using the configured retrieval job name).
Suggested dashboard queries:

```promql
sum by (endpoint, status_code) (rate(llm_requests_total{job="gateway"}[1m]))
sum(llm_active_requests{job="gateway"})
1000 * histogram_quantile(0.95, sum by (le) (rate(llm_ttft_seconds_bucket{job="gateway"}[1m])))
1000 * histogram_quantile(0.95, sum by (le) (rate(llm_tpot_seconds_bucket{job="gateway"}[1m])))
1000 * histogram_quantile(0.95, sum by (endpoint, le) (rate(llm_request_duration_seconds_bucket{job="gateway"}[1m])))
sum(rate(llm_output_tokens_total{job="gateway"}[1m]))
sum by (status_code) (rate(retrieval_requests_total[5m]))
1000 * sum(rate(retrieval_duration_seconds_sum[5m])) / sum(rate(retrieval_duration_seconds_count[5m]))
1000 * sum by (stage) (rate(retrieval_stage_duration_seconds_sum[5m])) / sum by (stage) (rate(retrieval_stage_duration_seconds_count[5m]))
```

Use requests/s, active count, milliseconds and tokens/s as appropriate.
Percentiles are bucket-based estimates. Sparse windows can give gaps/NaN;
a 5-second scrape can miss short active-request spikes. Token rate counts
completed stream tokens over a window, not instantaneous GPU decode speed.
Request duration includes fast errors and rejected requests; it is not a
success-only SLO measure. Check provisioned dashboard queries match the desired
aggregation and export manual dashboard changes before a reinstall.

## Tracing

Open Jaeger at http://127.0.0.1:16686 after a successful /ask request, select
service gateway and operation POST /ask, and open the most recent trace.
Inspect the retrieval and outbound Ollama/Qdrant calls. Use URL attributes
to confirm which generic POST span corresponds to each dependency.
Allow the batch exporter a few seconds to flush.

```bash
kubectl --context docker-desktop -n llm-serving logs deployment/otel-collector --tail=50
```

No trace after recent traffic? Check OTEL_EXPORTER_OTLP_ENDPOINT on both
instrumented workloads, Collector connectivity and export errors. Avoid
capturing sensitive prompt or document content in trace attributes.

## Qdrant backup, migration and recovery

The original standalone container used a Docker named volume
llm-serving-qdrant-data. The Kubernetes instance uses data-qdrant-0.
Do not delete either until recovery is no longer required and a backup has
been independently verified. Keep backup files outside the repository.

For a collection snapshot, choose SOURCE as the current source instance
(16333 for forwarded Kubernetes Qdrant, 6333 for the old host container).
Pause ingestion during migration to prevent divergent copies.

```bash
SOURCE=http://127.0.0.1:16333
COLLECTION=documents_all_minilm_22m
mkdir -p "$HOME/qdrant-backups"
curl -fsS -X POST "$SOURCE/collections/$COLLECTION/snapshots" | python -m json.tool
read -r -p "Snapshot filename: " SNAPSHOT
curl -fS "$SOURCE/collections/$COLLECTION/snapshots/$SNAPSHOT" -o "$HOME/qdrant-backups/$SNAPSHOT"
sha256sum "$HOME/qdrant-backups/$SNAPSHOT"
tar -tf "$HOME/qdrant-backups/$SNAPSHOT" | head -20
```

Compare SHA-256 with the snapshot creation response. For the January 2 lab
snapshot the checksum was 027c50bb0e923175dd18b7e8659af6a472d23451621621a90fa17e1fa05dd92d.

Restore only to a separate, confirmed empty target running a compatible Qdrant
version. In the original migration both instances used v1.20.3.
The target URL below is an example for a separately forwarded restore target;
set the actual URL and verify it is NOT the live source.

```bash
TARGET=http://127.0.0.1:26333
curl -fsS "$TARGET/collections" | python -m json.tool
```

Only after confirming the target is empty:

```bash
curl -fS -X POST "$TARGET/collections/$COLLECTION/snapshots/upload?priority=snapshot" -F "snapshot=@$HOME/qdrant-backups/$SNAPSHOT"
curl -fsS "$TARGET/collections/$COLLECTION" | python -m json.tool
curl -fsS "$TARGET/collections/$COLLECTION/points/scroll" -H 'Content-Type: application/json' -d '{"limit":10,"with_payload":true,"with_vector":false}' | python -m json.tool
```

Check collection schema, exact point count/IDs and payloads against the source
(paginate for larger collections), then verify actual retrieval and /ask.
Cut over only after validation. To roll back, restore the prior retrieval
QDRANT_URL and deploy the reviewed manifest; account for any writes since
cutover. Do not blindly overwrite the newer dataset or delete a live PVC.

## Rollout and persistence

For a deployment update, use a distinct image tag, update the manifest, apply
it, and watch the rollout. Example for the gateway:

```bash
kubectl --context docker-desktop -n llm-serving rollout status deployment/gateway --timeout=180s
kubectl --context docker-desktop -n llm-serving rollout history deployment/gateway
```

If a new revision fails and the prior revision is compatible, use
`kubectl --context docker-desktop -n llm-serving rollout undo deployment/gateway`,
then verify health, requests and logs. Reconcile the Git manifest afterward.
The 30-second termination grace period is an upper bound, not a mandatory wait.

A pod restart should retain Qdrant and Prometheus data with their PVCs intact.
Avoid deleting PVCs or resetting Docker Desktop during persistence tests.
For Prometheus, record a fixed query timestamp with a known result, restart
the pod only in a safe lab window, and query that exact timestamp afterward.
The local retention setting limits how far back samples remain available.

## Tests and handoff

Run default unit tests and pip check, then the opt-in isolated Redis integration
suite as described in the README. Expected results: 15 passing default tests,
7 skipped without Redis, or 22 passing with the integration suite enabled.

Review manifest changes and Git diff, confirm all expected pods/PVCs, verify /ask
sources, scrape targets and a cross-service trace before merging. Keep
benchmarks and sensitive local backups separate. Do not claim high availability,
cloud deployment, production security or GPU autoscaling from this local setup.
