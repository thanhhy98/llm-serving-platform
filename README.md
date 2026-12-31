# LLM Serving Platform

A local inference platform built around a FastAPI gateway, Ollama, and Qdrant.
It serves `qwen2.5:1.5b` for generation and uses `all-minilm:22m` embeddings for
document retrieval. The gateway supports streaming, readiness and liveness
probes, rate limiting, load shedding, and Prometheus metrics.

```text
Text files → ingest.py → Ollama embeddings → Qdrant
Client → FastAPI gateway → Ollama generation
                        ↘ Ollama embeddings + Qdrant retrieval for /ask
Grafana → Prometheus → gateway /metrics
```

## Local quickstart

Use Python 3.12, a running Ollama server, and Docker. Run the commands from the
repository root in Bash or Git Bash. If you are creating a new environment, use
your Python 3.12 interpreter to run `python -m venv .venv`. Activate it with
`source .venv/bin/activate` on Linux or `source .venv/Scripts/activate` in Git
Bash on Windows.

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
ollama pull qwen2.5:1.5b
ollama pull all-minilm:22m
```

Create a Qdrant container with a volume for its index. If the named container
already exists, use `docker start llm-serving-qdrant` instead.

```bash
docker run -d --name llm-serving-qdrant \
  -p 127.0.0.1:6333:6333 \
  -v llm-serving-qdrant-data:/qdrant/storage \
  qdrant/qdrant:v1.20.3
```

Create two sample documents, ingest them, and start the gateway.

```bash
mkdir -p .venv/readme-demo
printf '%s\n' 'Load shedding protects the server when all inference slots are busy.' > .venv/readme-demo/capacity.txt
printf '%s\n' 'Prometheus records time to first token for streaming requests.' > .venv/readme-demo/monitoring.txt

python ingest.py .venv/readme-demo/capacity.txt .venv/readme-demo/monitoring.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8003
```

`ingest.py` reads UTF-8 files up to 16 KiB each. It processes them in order and
stores vectors and source text in `documents_all_minilm_22m`. Each sample should
produce one chunk with a 384-dimensional embedding. Rerunning the same files
reuses the point IDs.

With Uvicorn running, verify the gateway from a second terminal.

```bash
curl -fsS http://127.0.0.1:8003/ready

curl -fsS http://127.0.0.1:8003/ask \
  -H 'Content-Type: application/json' \
  -d '{"question":"What happens when all inference slots are busy?"}'
```

`/ready` should report `ready`. `/ask` should explain load shedding and include
`capacity.txt` in its `sources` array. If the gateway reports that the
collection is missing, run ingestion against the same Qdrant instance the
gateway uses.

## Gateway API

| Endpoint | Behavior |
| --- | --- |
| `GET /health` | Reports that the gateway process is responding. |
| `GET /ready` | Checks that Ollama is reachable and has the generation model. |
| `POST /generate` | Generates a response from a JSON `prompt`. |
| `POST /generate/stream` | Streams newline-delimited JSON from a JSON `prompt`. |
| `POST /ask` | Embeds a JSON `question`, retrieves up to three chunks, and returns an `answer` and `sources`. |
| `GET /metrics` | Exposes request counts, duration, active requests, TTFT, TPOT, and streaming output token counts. |

Each gateway process admits up to three inference requests per 60 seconds and
runs one inference request at a time. The rate limiter returns `429` when the
window is full. Load shedding returns `503` when the inference slot is busy.

## Docker and Kubernetes

Build the gateway image. The Docker Desktop example uses
`host.docker.internal` to reach Ollama and Qdrant through their host ports.
For a local Python process, `OLLAMA_URL` defaults to `http://127.0.0.1:11434`
and `QDRANT_URL` defaults to `http://127.0.0.1:6333`.

```bash
docker build -t llm-serving-platform:local .
docker run -d --name llm-serving-gateway \
  -p 127.0.0.1:8001:8000 \
  -e OLLAMA_URL=http://host.docker.internal:11434 \
  -e QDRANT_URL=http://host.docker.internal:6333 \
  llm-serving-platform:local
```

For the local Docker Desktop Kubernetes cluster, apply the gateway manifest
after building the image. The Deployment runs one replica with `/health` as its
liveness probe and `/ready` as its readiness probe. The `ClusterIP` Service
gives the Pod a stable in-cluster address.

```bash
kubectl --context docker-desktop apply -f k8s/gateway.yaml
kubectl --context docker-desktop -n llm-serving rollout status deployment/gateway
kubectl --context docker-desktop -n llm-serving port-forward service/gateway 8000:8000
```

Leave the forward running and repeat the quickstart requests on port `8000`.
The manifest uses the local `llm-serving-platform:local` image, so it must be
available on the Kubernetes node. Ollama and the Qdrant container remain
dependencies of the gateway.

## Monitoring and CI

Prometheus scrapes `gateway:8000/metrics` every five seconds. Grafana provisions
the **LLM Gateway** dashboard with request rates, active requests, p95 request
duration, p95 streaming TTFT and TPOT, and streamed tokens per second.

```bash
kubectl --context docker-desktop apply -f k8s/prometheus.yaml -f k8s/grafana.yaml
kubectl --context docker-desktop -n llm-serving port-forward service/grafana 3000:3000
```

Open the [local dashboard](http://127.0.0.1:3000/d/llm-gateway). A fresh Grafana
instance starts with `admin` / `admin` and prompts for a password change. To
inspect scrape health, run the following in a separate terminal and open
[Prometheus Targets](http://127.0.0.1:9090/targets).

```bash
kubectl --context docker-desktop -n llm-serving port-forward service/prometheus 9090:9090
```

Prometheus stores samples in an ephemeral volume in this local deployment.
The [CI workflow](.github/workflows/ci.yml) runs the eight Python tests on pushes
and pull requests using Python 3.12. The tests mock Ollama and Qdrant.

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

Measured through the Kubernetes gateway with `load_test.py`. A request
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

The pause clears the gateway's rate-limit window when there is no other inference
traffic. These short bursts measure how the gateway behaves as simultaneous
requests arrive.
