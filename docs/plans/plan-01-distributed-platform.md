# Plan 01 — Distributed AI Inference Platform

**Status:** Completed local learning milestone (January 2, 2027)  
**Scope:** Former Weeks 13–14, building on the foundational LLM serving project.  
**Environment:** Windows 11, Docker Desktop Kubernetes v1.34.1, Git Bash, Python 3.12; host GPU AMD Radeon RX 9060 XT 16 GB.

## Objective

Evolve a single-process FastAPI inference gateway into a distributed, observable inference platform with independently deployable retrieval, global admission control, persistent storage and operational recovery.

The model runtime remains on the host. This milestone demonstrates gateway scaling and infrastructure behavior, not distributed GPU inference or production high availability.

## Architecture at the end of Plan 01

```mermaid
flowchart LR
    C[Client] --> S[Gateway Service]
    subgraph K8s[llm-serving namespace]
      S --> G[Gateway Deployment: 3 replicas]
      G --> R[(Redis)]
      G --> T[Retrieval Deployment]
      T --> Q[(Qdrant StatefulSet + 2 GiB PVC)]
      P[Prometheus + 5 GiB PVC] -. scrape .-> G
      P -. scrape .-> T
      F[Grafana] --> P
      G -. OTLP .-> O[OTel Collector]
      T -. OTLP .-> O
      O --> J[Jaeger]
    end
    G --> L[Host Ollama: generation]
    T --> E[Host Ollama: embeddings]
```

| Component | Responsibility |
| --- | --- |
| Gateway | Validate, admit, orchestrate RAG, serve generation and streaming |
| Retrieval | Generate embeddings and query documents independently of the gateway |
| Redis | Shared sliding-window rate limit and concurrency lease |
| Ollama | Host model runtime: qwen2.5:1.5b and all-minilm:22m |
| Qdrant | Persist 384-dimensional cosine vectors and source payloads |
| Prometheus / Grafana | Per-pod discovery, aggregation and dashboards |
| OpenTelemetry / Jaeger | Cross-service HTTP tracing |

## Checkpoints and evidence

### 1. Kubernetes lifecycle and networking

- [x] Replaced a deleted gateway pod; the Deployment restored its desired state.
- [x] Scaled the gateway from one to three replicas.
- [x] Sent 30 separate health requests through the Service: 30 HTTP 200 responses, distributed 10 / 6 / 14 across the three pods.
- [x] Installed Metrics Server for the local cluster and verified kubectl top.
- [x] Demonstrated CPU HPA (target 60%, range 1–5): observed scale-up from three to five replicas at 112% utilization relative to CPU requests.
- [x] Demonstrated a failed readiness rollout and successful rollback.

CPU HPA was a learning experiment, not evidence of higher model throughput. The gateway returned to a fixed three-replica baseline for distributed admission-control tests. The local Metrics Server TLS verification workaround is not a production security configuration.

### 2. Redis-backed admission control

A process-local deque and semaphore do not coordinate between replicas. Redis supplies a single shared policy instead.

- Sliding-window budget: 3 admissions per 60 seconds.
- Global concurrency: one inference slot across all three inference endpoints.
- Rate limiting: atomic Lua operation using Redis time and a sorted set (llm:rate_limit:global).
- Concurrency: SET NX EX with a random owner token, 180-second lease and atomic owner-checked release (llm:concurrency:global).
- Rate rejection: HTTP 429 with Retry-After.
- Busy inference or coordination failure: HTTP 503.
- Without REDIS_URL, local process-only limits support development mode.

- [x] Cross-pod rate-limit experiment: 422, 422, 422, 429 for four invalid requests, with three entries in Redis.
- [x] Redis integration suite covers global concurrency, release after inference failure, wrong-owner protection, expiration and fail-closed behavior.

Invalid requests and requests rejected by the concurrency limiter may still consume rate budget because rate admission occurs before validation and concurrency admission.

### 3. Retrieval microservice

- [x] Extracted retrieval from the gateway into retrieval.py and an independent container.
- [x] Created Dockerfile.retrieval and Kubernetes Deployment/Service.
- [x] Verified gateway-to-retrieval HTTP connectivity.
- [x] Verified end-to-end POST /ask with source documents.

Request flow: POST /ask → Redis admission → POST /retrieve → Ollama embedding → Qdrant search → gateway generation → answer and sources.

Example: “Why is load shedding important?” returned an answer backed by capacity.txt:

> Load shedding protects the inference server when all concurrency slots are occupied.

The same response also included monitoring.txt with a substantially lower similarity score. Top-k retrieval alone does not establish relevance; a calibrated similarity threshold and grounded-answer evaluation remain future improvements.

### 4. Persistent storage and migration

- [x] Created a Qdrant collection snapshot from the original Docker volume, downloaded it outside the container and verified SHA-256.
- [x] Restored the collection into a Qdrant StatefulSet using a 2 GiB PVC.
- [x] Verified two original point IDs, payloads and collection dimensions.
- [x] Verified the restored collection and successful RAG after pod replacement.
- [x] Replaced Prometheus emptyDir with a 5 GiB PVC and Recreate deployment strategy.
- [x] Verified a historical Prometheus sample survived a restart.

Backup: documents_all_minilm_22m-4866504637125583-2027-01-02-00-29-22-0.snapshot  
SHA-256: 027c50bb0e923175dd18b7e8659af6a472d23451621621a90fa17e1fa05dd92d

Retain the independently downloaded backup and old Docker volume until they are no longer required for recovery. Do not delete the PVC to test pod recovery; Docker Desktop hostpath uses a Delete reclaim policy. Old ephemeral Prometheus history was not migrated.

### 5. Metrics and tracing

- [x] Replaced gateway Service scraping with namespace-scoped pod discovery and RBAC.
- [x] Verified three healthy gateway targets.
- [x] Aggregated gateway request rate, active requests, latency histograms, TTFT, TPOT and output token rates.
- [x] Added retrieval request, duration, embedding and vector-search metrics.
- [x] Deployed OpenTelemetry Collector and Jaeger.
- [x] Observed a POST /ask trace with two instrumented services, six spans and about 3.4 seconds elapsed.

Two observed retrieval requests:

| Metric | First | Second |
| --- | ---: | ---: |
| Retrieval duration | 1433 ms | 28 ms |
| Embedding | 1411 ms | 15 ms |
| Vector search | 6 ms | 8 ms |

The second request was much faster, principally in embedding. These are individual observations, not proof of a cache hit or a sustained benchmark. Nested trace durations overlap; do not sum parent and child spans.

## Verification commands

From the repository root in an activated Git Bash virtual environment:

```bash
kubectl config current-context
kubectl -n llm-serving get deployments,statefulsets,pods,pvc
python -m unittest discover -s tests -v
python -m pip check
```

For the full 22-test run, first prepare the isolated Redis integration test container described in the [README](../../README.md#testing), then run:

```bash
RUN_REDIS_TESTS=1 python -m unittest discover -s tests -v
```

Never point an integration test that resets Redis state at the active platform coordination database.

With the gateway forwarded to port 8000:

```bash
curl -fsS http://127.0.0.1:8000/ask \
  -H 'Content-Type: application/json' \
  -d '{"question":"Why is load shedding important?"}' |
  python -m json.tool
```

With Prometheus forwarded to port 19090:

```bash
curl -fsSG http://127.0.0.1:19090/api/v1/query \
  --data-urlencode 'query=sum(up{job="gateway"})' |
  python -m json.tool
```

Expected at the fixed three-replica baseline: 3. If a later plan has modified replica counts, compare with the actual deployment rather than treating 3 as a universal requirement.

## Verified milestone results

| Check | Observed result |
| --- | --- |
| Gateway availability | 3/3 replicas ready |
| Platform workload status | 10/10 pods ready at the milestone checkpoint |
| PVCs | 2 bound, 7 GiB requested |
| Qdrant migration | Both original points retained |
| Global admission control | Verified across pods |
| Historical Prometheus data | Retained after restart |
| RAG contract and retrieval tests | 15 passed |
| Redis integration tests | 7 passed |
| Full test suite | 22 passed in Plan 01 |
| Python dependencies | pip check passed |

## Limitations and trade-offs

- Single-node local cluster; replica count is not node-level HA.
- The gateway is distributed, but Ollama is a single external backend.
- One global rate budget and one concurrency slot are intentionally restrictive laboratory settings, not a production capacity estimate.
- Redis is single-instance and ephemeral; lease renewal and fencing are not implemented.
- An expired lease or Redis restart can weaken the concurrency guarantee.
- Single-replica Qdrant and local PVCs are not fault-tolerant cloud storage.
- Manual Grafana persistence and durable trace retention were not verified at this milestone.
- Authentication, TLS, tenant isolation, network policies, alerting and GPU-aware scheduling remain future work.

## Deliverables

Gateway and retrieval code, ingestion CLI, tests, Kubernetes manifests, Redis coordination, persistent Qdrant and Prometheus storage, observability, and [architecture](../architecture.md) / [runbook](../runbook.md) documentation.

**Next:** [Plan 02 — Knative Serving](plan-02-knative-serving.md), extending the gateway with request-driven autoscaling, revisions and canary routing.
