# Kubernetes Serverless Inference with Knative

## Objective

Extend the distributed LLM serving platform with request-driven autoscaling, scale-to-zero, revision management, canary deployments, and serverless inference routing.

## Environment

- Windows 11 with Docker Desktop
- Kubernetes v1.34.1
- Knative Serving v1.23.2
- Kourier ingress
- AMD Radeon RX 9060 XT 16GB
- Ollama with Qwen2.5 1.5B

## Implemented Features

- Knative Serving and Kourier installation
- Scale-to-zero demonstration
- Concurrency-based autoscaling from one to three replicas
- Revision-based traffic splitting and rollback
- Knative deployment of the LLM gateway
- Streaming inference and RAG endpoints
- Shared Redis admission control across both gateway deployment types
- Prometheus discovery of Knative gateway pods
- Grafana deployment comparison dashboard
- Distributed tracing through OpenTelemetry and Jaeger

## Benchmark Results

### Knative Gateway Cold vs Warm

The Ollama model was kept warm to help isolate gateway startup overhead.

| Metric | Cold gateway | Warm gateway |
|---|---:|---:|
| Total latency | 2030.08 ms | 171.32 ms |
| Client TTFT | 1896.20 ms | 30.30 ms |
| Model load | 3.50 ms | 3.50 ms |
| Prefill | 7.68 ms | 8.27 ms |
| Decode | 133.87 ms | 140.32 ms |
| Output tokens | 23 | 23 |

The measured cold request had approximately 62.58 times higher TTFT and 11.85 times higher total latency.

These are individual observations, not statistically representative benchmarks.

### Canary Deployment

| Revision | Configured traffic | Observed requests |
|---|---:|---:|
| Stable | 80% | 81 |
| Candidate | 20% | 19 |

After rollback, all 30 verification requests reached the stable revision.

### Shared Rate Limiting

Four alternating requests across the conventional and Knative gateways returned:

- Request 1: HTTP 422
- Request 2: HTTP 422
- Request 3: HTTP 422
- Request 4: HTTP 429

This demonstrates that both gateway types share the same global admission limit.

## Observability

Prometheus discovers conventional and Knative gateway pods separately.

Grafana compares request rate, p95 TTFT, and active requests by deployment type.

Jaeger traces demonstrate context propagation between the gateway and retrieval microservice, including outbound embedding and vector search operations.

## Testing

- 15 regression tests passed.
- 7 Redis integration tests skipped in the default test run. These previously passed in Week 14.
- Dependency validation passed.

## Limitations

- Kubernetes runs on a single local node.
- Ollama remains outside Kubernetes.
- Scaling gateway replicas does not increase GPU inference capacity.
- Gateway scale-to-zero does not unload the Ollama model.
- Application-side TTFT excludes Knative activation overhead.
- Redis is a shared dependency and single point of failure.
- Retrieval remains a conventional Kubernetes Deployment.

## Next Phase

Integrate KServe to explore Kubernetes-native model serving and model lifecycle management.