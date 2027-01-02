# LLM Serving Platform

A local, distributed AI inference platform for learning model serving, Kubernetes,
LLM performance engineering and reliability. Built with FastAPI, Ollama, Qdrant,
Redis, Prometheus, Grafana, OpenTelemetry and Jaeger.

## Architecture

```mermaid
flowchart LR
    Client --> Service[Gateway Service]
    subgraph K8s[Docker Desktop Kubernetes · llm-serving]
      Service --> G1[Gateway 1]
      Service --> G2[Gateway 2]
      Service --> G3[Gateway 3]
      G1 --> Redis[(Redis)]
      G2 --> Redis
      G3 --> Redis
      G1 --> Retrieval[Retrieval Service]
      G2 --> Retrieval
      G3 --> Retrieval
      Retrieval --> Qdrant[(Qdrant · PVC)]
      Prom[Prometheus · PVC] -. scrape .-> G1
      Prom -. scrape .-> G2
      Prom -. scrape .-> G3
      Prom -. scrape .-> Retrieval
      Grafana --> Prom
      G1 -. OTLP .-> Collector[OTel Collector]
      G2 -. OTLP .-> Collector
      G3 -. OTLP .-> Collector
      Retrieval -. OTLP .-> Collector
      Collector --> Jaeger
    end
    G1 --> Ollama[Host Ollama]
    G2 --> Ollama
    G3 --> Ollama
    Retrieval --> Ollama
    Ingest[ingest.py] --> Ollama
    Ingest -->|local port-forward| Qdrant
```

- Three gateway replicas share a global sliding-window rate limit and a single
  inference admission slot via Redis. Standalone mode uses process-local limits.
- Retrieval is independently deployable. It embeds questions with
  `all-minilm:22m`, searches Qdrant, and returns source chunks.
- Gateway generation uses `qwen2.5:1.5b` in host Ollama, including streaming.
- Qdrant uses a StatefulSet and a 2 GiB PVC; Prometheus uses a 5 GiB PVC.
- Prometheus discovers individual gateway pods rather than scraping a single
  load-balanced Service endpoint.
- Jaeger displays cross-service traces exported through an OpenTelemetry Collector.

See [architecture](docs/architecture.md) and [operational runbook](docs/runbook.md)
for design decisions, verification and recovery procedures.

## Implementation Roadmap

- [x] [Plan 01 — Distributed AI Platform](docs/plans/plan-01-distributed-platform.md)
- [x] [Plan 02 — Knative Serving](docs/plans/plan-02-knative-serving.md)
- [ ] [Plan 03 — KServe](docs/plans/plan-03-kserve.md)
- [ ] Plan 04 — GPU Infrastructure
- [ ] Plan 05 — High-Performance LLM Serving
- [ ] Plan 06 — Cloud AI Infrastructure
- [ ] Plan 07 — Production Reliability

## Documentation

- [AI Infrastructure Roadmap](docs/roadmap.md)
- [System Architecture](docs/architecture.md)
- [Operational Runbook](docs/runbook.md)

## Current validation

January 2, 2027 — local Windows 11 Docker Desktop environment:

| Check                                     | Observed result                                                |
| ----------------------------------------- | -------------------------------------------------------------- |
| Gateway replicas                          | 3/3 ready                                                      |
| Platform pods                             | 10/10 running and ready                                        |
| Qdrant restore                            | 2 original points, original IDs and source texts               |
| Storage                                   | 2 PVCs bound, 7 GiB requested in total                         |
| Prometheus gateway discovery              | 3 targets UP                                                   |
| Historical Prometheus query after restart | Sample retained                                                |
| Distributed rate limiting                 | Fourth request rejected across replicas                        |
| Distributed trace for POST /ask           | 2 instrumented services, 6 spans, ~3.4 s                       |
| Tests                                     | 22 passed (15 unit/contract tests + 7 Redis integration tests) |
| Python dependencies                       | pip check passed                                               |

These are local lab results, not production availability or capacity guarantees.

## Prerequisites

- Python 3.12, Docker Desktop, Git Bash on Windows 11 (or Bash on Linux).
- Running Ollama with the generation and embedding models installed.
- Kubernetes enabled in Docker Desktop for the distributed deployment.
- Git repository checked out at the intended revision.

```bash
python -m venv .venv
source .venv/Scripts/activate  # Linux: source .venv/bin/activate
python -m pip install -r requirements.txt
ollama pull qwen2.5:1.5b
ollama pull all-minilm:22m
```

## Local quickstart (without Kubernetes)

For a fresh standalone Qdrant instance:

```bash
docker run -d --name llm-serving-qdrant \
  -p 127.0.0.1:6333:6333 \
  -v llm-serving-qdrant-data:/qdrant/storage \
  qdrant/qdrant:v1.20.3
```

If that container already exists, use `docker start llm-serving-qdrant` instead.
Do not reset an existing volume. After migrating to Kubernetes Qdrant, use the
Kubernetes quickstart rather than indexing new documents into the old container.

```bash
mkdir -p .venv/readme-demo
printf '%s\n' 'Load shedding protects the server when all inference slots are busy.' > .venv/readme-demo/capacity.txt
printf '%s\n' 'Prometheus records time to first token for streaming requests.' > .venv/readme-demo/monitoring.txt
python ingest.py .venv/readme-demo/capacity.txt .venv/readme-demo/monitoring.txt
```

Run each service in its own activated terminal, with Redis and OTLP environment
variables unset for standalone mode:

```bash
python -m uvicorn retrieval:app --host 127.0.0.1 --port 8001
```

```bash
RETRIEVAL_URL=http://127.0.0.1:8001 \
  python -m uvicorn app:app --host 127.0.0.1 --port 8003
```

```bash
curl -sS -i http://127.0.0.1:8003/ask \
  -H 'Content-Type: application/json' \
  -d '{"question":"What happens when all inference slots are busy?"}'
```

The answer should include the relevant source. Ingestion handles UTF-8 files
up to 16 KiB each, with small text chunks, 384-dimensional vectors and stable
point IDs for identical file names and contents. Edited files can create new
points; ingestion does not automatically remove superseded document versions.

## Kubernetes quickstart

Check the context and the image tags in the manifests before deployment.
The commands below use the tracing-v1 tags from the verified Week 14 lab;
if your manifests have changed, build the exact tags specified there.

```bash
kubectl --context docker-desktop get nodes
grep -n 'image:' k8s/gateway.yaml k8s/retrieval.yaml
docker build -t llm-serving-platform:tracing-v1 .
docker build -f Dockerfile.retrieval -t llm-retrieval:tracing-v1 .
kubectl --context docker-desktop create namespace llm-serving --dry-run=client -o yaml | kubectl --context docker-desktop apply -f -
kubectl --context docker-desktop apply -f k8s/redis.yaml -f k8s/qdrant.yaml
kubectl --context docker-desktop apply -f k8s/jaeger.yaml -f k8s/otel-collector.yaml
kubectl --context docker-desktop apply -f k8s/retrieval.yaml -f k8s/gateway.yaml
kubectl --context docker-desktop apply -f k8s/prometheus-rbac.yaml -f k8s/prometheus-pvc.yaml
kubectl --context docker-desktop apply -f k8s/prometheus.yaml -f k8s/grafana.yaml
kubectl --context docker-desktop -n llm-serving get deployments,statefulsets,pods,pvc
```

Gateway and retrieval images use local image tags. Host Ollama is reached at
`http://host.docker.internal:11434`. Qdrant and Redis use in-cluster Services.
This assumes the host Ollama server is reachable from the cluster.

The Qdrant collection must be populated before RAG requests succeed.
For a fresh deployment, create the two demo files from the local quickstart
(if you skipped it, run only the mkdir and printf commands, not local ingestion).
Open a separate terminal:

```bash
kubectl --context docker-desktop -n llm-serving port-forward svc/qdrant 16333:6333
```

Then ingest into that instance:

```bash
QDRANT_URL=http://127.0.0.1:16333 python ingest.py .venv/readme-demo/capacity.txt .venv/readme-demo/monitoring.txt
```

For an existing collection, verify its contents first; do not recreate or
restore over it. See the runbook for snapshot migration.

Forward the gateway in its own terminal:

```bash
kubectl --context docker-desktop -n llm-serving port-forward svc/gateway 8000:8000
```

```bash
curl -fsS http://127.0.0.1:8000/ready
curl -sS -i http://127.0.0.1:8000/ask \
  -H 'Content-Type: application/json' \
  -d '{"question":"Why is load shedding important?"}'
```

Port-forwarding chooses a backing pod; it is not a multi-replica load-balancing
test. Verify balancing separately from inside the cluster.

## API and admission policy

| Endpoint                 | Purpose                                               |
| ------------------------ | ----------------------------------------------------- |
| GET /health              | Gateway process liveness                              |
| GET /ready               | Ollama reachability and generation model check        |
| POST /generate           | JSON prompt to generated text                         |
| POST /generate/stream    | NDJSON token-fragment stream                          |
| POST /ask                | Question to grounded answer and retrieved sources     |
| GET /metrics             | Prometheus gateway metrics                            |
| POST /retrieve           | Internal retrieval service: question to source chunks |
| GET /metrics (retrieval) | Retrieval requests, duration and stage latency        |

With Redis configured, the three inference endpoints share a global limit of
3 admissions per 60 seconds and one concurrent slot. Rate limiting runs before
concurrency control and validation, so a rejected or invalid request may use
rate budget. HTTP 429 signifies rate exhaustion; HTTP 503 may signify a busy
slot or unavailable coordination/dependency. Check the response detail.

## Observability

Run each forward in a separate terminal:

```bash
kubectl --context docker-desktop -n llm-serving port-forward svc/grafana 13000:3000
kubectl --context docker-desktop -n llm-serving port-forward svc/prometheus 19090:9090
kubectl --context docker-desktop -n llm-serving port-forward svc/jaeger 16686:16686
```

- [Grafana](http://127.0.0.1:13000/)
- [Prometheus targets](http://127.0.0.1:19090/targets)
- [Jaeger](http://127.0.0.1:16686/)

PromQL for gateway health: `count(up{job="gateway"})` and
`sum(up{job="gateway"})` should both be 3 when three replicas are running.
Thresholds and example aggregation queries are in the runbook. Check provisioned
Grafana queries and dashboard persistence separately; manual dashboard edits
are not automatically committed to Git.

## Testing

```bash
python -m unittest discover -s tests -v
python -m pip check
```

Default discovery runs 15 tests and skips the 7 opt-in Redis integration tests.
Run all 22 using a disposable Redis instance:

```bash
docker run -d --rm --name llm-redis-test -p 127.0.0.1:16379:6379 redis:7-alpine
docker exec llm-redis-test redis-cli PING
RUN_REDIS_TESTS=1 python -m unittest discover -s tests -v
docker stop llm-redis-test
```

Tests mock Ollama and Qdrant HTTP responses. Redis tests use real Lua and lock
operations with two independent application instances and namespaced test keys;
Redis failure paths use simulated exceptions. This is not a substitute for
end-to-end multi-pod fault injection.

The existing [CI workflow](.github/workflows/ci.yml) was documented as running
default test discovery. Confirm its current configuration and enable Redis
integration explicitly in CI as a follow-up.

## Local inference benchmark

Measured on a Windows desktop with a Ryzen 5 7500F, 32 GB RAM, and a
Radeon RX 9060 XT 16 GB. `python benchmark.py 10` sends one streaming request
directly to Ollama using `qwen2.5:1.5b`. Each row represents one request with
100 input tokens and 24 output tokens. Cold runs had zero cached input tokens.
Warm runs reused 99 cached tokens. `ollama ps` reported `100% CPU` or `100% GPU`
for the respective runs.

| Processor | Condition | Total latency |        TTFT |     TPOT | Decode throughput |
| --------- | --------- | ------------: | ----------: | -------: | ----------------: |
| CPU       | Cold      |   2,135.63 ms | 1,483.18 ms | 26.99 ms |    36.89 tokens/s |
| CPU       | Warm      |     544.22 ms |    46.09 ms | 20.65 ms |    48.23 tokens/s |
| GPU       | Cold      |   2,897.97 ms | 2,758.18 ms |  5.77 ms |   172.67 tokens/s |
| GPU       | Warm      |     177.88 ms |    33.13 ms |  5.97 ms |   167.07 tokens/s |

The warm GPU run decoded 3.46 times faster than the warm CPU run. The cold CPU
request finished sooner, with a measured model load of 1.04 seconds on CPU
versus 2.67 seconds on GPU.

To repeat the CPU run, temporarily set `"num_gpu": 0` in the `options`
dictionary in `benchmark.py`. Unload the model with `ollama stop qwen2.5:1.5b`
before the cold request, verify processor placement with `ollama ps`, and run
the same prompt again for the warm measurement. Remove the override and unload
the model once more to repeat with automatic GPU placement.

## Gateway goodput under burst load

Historical measurements through the Kubernetes gateway with `load_test.py`, before the current distributed coordination changes. These are not a multi-replica capacity benchmark. A request
counts as good if it returns HTTP 200, completes the stream, and delivers
its first token within 2 seconds. Goodput is good requests divided by the
elapsed time of the burst.

| Burst                       | HTTP 200 | HTTP 429 | HTTP 503 | Good rate |    Goodput | Successful request TTFT |
| --------------------------- | -------: | -------: | -------: | --------: | ---------: | ----------------------: |
| 1 request                   |        1 |        0 |        0 |      100% | 4.50 req/s |                   87 ms |
| 5 requests, first run       |        1 |        3 |        1 |       20% | 3.53 req/s |                  151 ms |
| 5 requests, isolated repeat |        1 |        2 |        2 |       20% | 4.25 req/s |                  104 ms |

To repeat the measurement, forward the gateway to local port `8000`, warm the
model with `python benchmark.py 10`, and then send one burst at a time:

```bash
python load_test.py 1
sleep 65
python load_test.py 5
```

The pause allows the rate-limit window to clear when there is no other inference
traffic. These short bursts measure how the gateway behaves as simultaneous
requests arrive.

## Scope and limitations

This is a single-node local development platform: Ollama runs outside Kubernetes
and shares one GPU; scaling the gateway cannot multiply GPU throughput.
Redis, retrieval, Qdrant and the observability components are single instances.
The Redis lock has a fixed lease, the storage class is node-local, and Jaeger
uses temporary trace storage. Production authentication, TLS, cloud deployment,
GPU scheduling and an inference-engine autoscaling strategy are future work.
