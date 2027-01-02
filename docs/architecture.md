# Architecture and design decisions

## Request flow

```mermaid
sequenceDiagram
    participant C as Client
    participant G as Gateway replica
    participant R as Redis
    participant T as Retrieval service
    participant O as Host Ollama
    participant Q as Qdrant
    C->>G: POST /ask
    G->>R: Atomic rate limit + acquire lease
    alt admitted
        G->>T: POST /retrieve
        T->>O: POST /api/embed
        O-->>T: 384-dimensional vector
        T->>Q: Query top 3 points
        Q-->>T: Ranked source chunks
        T-->>G: Sources
        opt sources available
            G->>O: POST /api/generate
            O-->>G: Generated answer
        end
        G->>R: Release only if owner matches
        G-->>C: Answer + sources (or no-context response)
    else denied
        G-->>C: 429 or 503
    end
```

The diagram shows the successful control flow conceptually; the actual lock
release occurs in middleware cleanup after the ASGI response lifecycle.

## Service boundaries

| Component | Responsibility | State / scaling |
| --- | --- | --- |
| Gateway | Validation, admission, generation, streaming, RAG orchestration | 3 replicas; process metrics; shared Redis controls |
| Retrieval | Embed question and query Qdrant | 1 replica; independent deployment |
| Redis | Rate-limit timestamps and concurrency ownership | 1 replica; shared ephemeral control state |
| Qdrant | Vector collection, text and document metadata | StatefulSet, 1 replica, 2 GiB RWO PVC |
| Ollama | Generation and embedding models | Windows host; one shared backend |
| Prometheus | Discover pods and collect time series | 1 replica, 5 GiB RWO PVC |
| Grafana | Dashboard presentation | 1 replica; persistence of manual changes not verified |
| OTel Collector | Receive and forward distributed traces | 1 replica |
| Jaeger | Trace search and timelines | 1 replica; temporary storage |

## Admission control

The gateway evaluates a Redis Lua sliding-window rate limiter, using Redis time
and a sorted set, so separate replicas agree on the rate budget. The concurrency
limiter acquires a lock with SET NX EX; the random owner token and atomic
compare-and-delete prevent a stale worker from deleting another worker's lock.
The current policy is 3 admissions per 60 seconds and one concurrent request
across all inference endpoints. The lease is 180 seconds.

When a gateway cannot access Redis, inference fails closed. Without REDIS_URL,
local rate and semaphore controls are used instead. Local mode is not equivalent
to distributed mode.

Limitations: no lease renewal or fencing; lease expiration, Redis restart,
client disconnect or an inference request that outlives the lease can weaken
the intended global concurrency guarantee. Rate admission precedes request
validation and concurrency rejection. This is one global budget, not a tenant
quota or fairness mechanism.

## Storage and retrieval

The collection documents_all_minilm_22m uses 384-dimensional cosine vectors.
Ingestion uses stable content-derived identifiers and sends chunk text plus
document metadata alongside embeddings. A repeated identical document reuses
IDs; modifications do not automatically delete earlier versions. Retrieval
returns up to 3 matches, without a minimum similarity threshold, so a returned
source is not necessarily relevant. The prompt requests source-grounded
answers, but the small generation model is not guaranteed to comply.

Qdrant was migrated using an independently downloaded and checksum-verified
collection snapshot, then restored into a Kubernetes StatefulSet. The two known
points (capacity.txt and monitoring.txt) were observed in the restored instance.
The original Docker volume and snapshot are rollback assets.

Prometheus historical samples were verified after a restart using the same
fixed evaluation timestamp. The transition from emptyDir to PVC did not migrate
the old ephemeral history. Both PVCs use Docker Desktop hostpath storage, not
replicated cloud storage. The observed StorageClass has Delete reclaim policy;
deleting a PVC can remove its underlying data.

## Observability

Prometheus uses pod discovery, scoped to llm-serving via RBAC. Scraping every
gateway replica is necessary for meaningful rate and histogram aggregation.
Use sum of per-pod counter rates, not a rate of summed raw counters. Merge
histogram bucket rates before estimating percentiles.

Observed /ask trace (January 2, 2027): about 3.4 seconds, 2 instrumented
services, 6 spans. The retrieval branch took about 1.4 seconds; the final
gateway outbound POST took about 2.0 seconds. The retrieval child calls included
one roughly 1.4-second call and one 21.9 ms call. The call order and separate
stage metrics suggest embedding and Qdrant search respectively; inspect HTTP
URL attributes to confirm. Nested spans overlap and should not be added as
independent durations.

In a separate pair of observed RAG requests, retrieval durations were 1433 ms
and 28 ms. Embedding accounted for about 1411 ms and 15 ms respectively;
vector search was about 6 and 8 ms. This illustrates latency variation, not a
controlled sustained benchmark or proof of a cache hit.

Trace context propagates across the gateway and retrieval HTTP calls.
Ollama and Qdrant are observed through outbound client spans, not instrumented
inside those services by this project. Redis internals and GPU kernels are not
visible in these traces.

## Reliability and next steps

Pod replacement, service routing, a CPU-based HPA exercise and a failed
readiness rollout with rollback were demonstrated in earlier lab steps.
CPU autoscaling of an I/O-heavy gateway is not evidence of GPU autoscaling.
The verified end-of-Week-14 snapshot contains 3 gateway replicas, 7 other
platform pods and 2 bound PVCs.

Remaining production work: authentication and authorization, TLS, network
policies, secret handling, HA coordination/data services, external durable
backups, persistent trace/dashboard storage, stronger dependency health
checks, lease hardening, alerting and GPU-aware capacity management. Neither
Knative nor KServe nor a cloud deployment has been implemented in this checkpoint.
