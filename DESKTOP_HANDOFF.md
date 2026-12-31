# AI Inference Platform desktop handoff

## Project and working style

I am a full-stack developer transitioning into AI Infrastructure. This is my
portfolio project for Week 12, the final week of my current roadmap. Keep RAG
simple and focus on inference serving, reliability, and deployment.

- Laptop used so far: MacBook Air 2017 running Ubuntu with 8 GB RAM.
- Desktop: Ryzen 7500F, 32 GB RAM, and Radeon RX 9060 XT 16 GB. Confirm the
  desktop OS and Docker setup before choosing platform-specific commands.
- Inspect the repository first. Work on one checkpoint at a time, explain each
  component and important command, and let me run or verify the checkpoint.
- The laptop checkout was at commit `75915ed`, tracked by its local
  `origin/main` reference, when this handoff was written.

## Implemented and verified

- Ollama serves `qwen2.5:1.5b`. The gateway has non-streaming and streaming
  generation endpoints, health and readiness probes, concurrency limiting and
  load shedding, rate limiting, and Prometheus metrics.
- `benchmark.py` measures TTFT, TPOT, and output token throughput.
  `load_test.py` checks a TTFT SLO and goodput. CPU and GPU inference benchmarks
  were run earlier. Keep raw benchmark logs for the later write-up.
- `ingest.py` reads one small UTF-8 text file, chunks it, embeds it locally with
  `all-minilm:22m`, and upserts vectors and source text into Qdrant's
  `documents_all_minilm_22m` collection. The laptop returned 384 dimensions.
  Rerunning ingestion of the same sample left one point with the same ID.
- `POST /ask` embeds the question, retrieves up to three chunks from Qdrant,
  and sends the retrieved text and question to Qwen. The live laptop test
  answered the load-shedding question and returned `ingestion-checkpoint.txt`
  as its source. The cosine similarity was about 0.646 for that query.
  This verified the end-to-end path with one document.
- All six tests in `tests/test_rag.py` passed on the laptop. They use mocked
  upstream HTTP responses and need no running Ollama or Qdrant.

## Resume here

**Next checkpoint: build and run the Docker gateway on the desktop.** The
repository has a Dockerfile, a small build context, pinned Python dependencies,
and configurable `OLLAMA_URL` and `QDRANT_URL` environment variables. The image
build and the container smoke test are still pending. The Codex workspace
could not connect to a Docker daemon.

On the desktop, open the repository and check the OS, which Docker context is
active, and whether Ollama and Qdrant are running. The earlier smoke test used
ports 11434 for Ollama, 6333 for Qdrant, and 8001 for the gateway. For native
Linux Docker, host networking lets the gateway reach both local services on
loopback. Docker Desktop requires enabling host networking for that approach.
Use the environment variables when the dependencies have different addresses.

The laptop's Ollama models and Qdrant data volume live outside Git. If starting
fresh on the desktop, pull `qwen2.5:1.5b` and `all-minilm:22m`, start a local
Qdrant instance, and ingest this sample from a file named
`ingestion-checkpoint.txt`:

> Load shedding protects the inference server when all concurrency slots are busy.

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python ingest.py /path/to/ingestion-checkpoint.txt
docker build -t llm-serving-platform:local .
```

Use the first three commands from an activated Python 3.12 virtual environment.
For the container smoke test, confirm `GET /ready` reports ready, then send
`POST /ask` with:

```json
{"question":"What happens when all inference slots are busy?"}
```

The response should contain a load-shedding answer and
`ingestion-checkpoint.txt` in its sources. An existing local copy of the
sample is enough for this test.

After the Docker checkpoint, the remaining roadmap items are Kubernetes
deployment, Prometheus and Grafana dashboards, GitHub Actions CI, and the
benchmark write-up and README.
