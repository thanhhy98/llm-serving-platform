# AI Infrastructure Roadmap

**Project:** LLM Serving Platform  
**Learning approach:** Milestone-driven, not calendar-driven. Progress is measured by working infrastructure, reproducible experiments and documented evidence.  
**Primary career direction:** AI Infrastructure Engineer / AI Platform Engineer  
**Last reviewed:** January 2, 2027

## Current progress

| Stage | Focus | Status |
| --- | --- | --- |
| Foundation | Linux, networking, Docker, Kubernetes, MLflow, local LLM serving and RAG | Completed learning milestones |
| [Plan 01](plans/plan-01-distributed-platform.md) | Distributed AI inference platform | Completed local technical milestone |
| [Plan 02](plans/plan-02-knative-serving.md) | Knative serverless gateway | Technical experiments verified; final documentation and merge pending confirmation |
| [Plan 03](plans/plan-03-kserve.md) | Kubernetes-native model serving | Next |
| Plan 04 | GPU infrastructure | Planned |
| Plan 05 | High-performance LLM serving | Planned |
| Plan 06 | Cloud AI infrastructure | Planned |
| Plan 07 | Production reliability | Planned |

Future plan numbers indicate learning order, not a fixed duration. Update statuses only after reviewing the relevant implementation and evidence.

## Foundation — Infrastructure and inference fundamentals

- Linux, process management, memory, storage and networking.
- Git, Python, Docker images, containers and deployment basics.
- Kubernetes pods, Deployments, Services, scheduling and health probes.
- MLflow experiment tracking and basic predictive model serving.
- Ollama inference, CPU/GPU benchmarking, streaming and FastAPI.
- Embedding generation, vector search and basic RAG with source attribution.
- Initial metrics, request admission, SLOs and load testing.

These foundations support the portfolio project. They do not imply that every underlying technology has been mastered.

## Plan 01 — Distributed AI Inference Platform

**Goal:** Scale the inference gateway and separate application concerns while preserving safe access to a shared model backend.

- [x] Kubernetes scheduling, service routing and pod recovery demonstrated.
- [x] CPU HPA and rollout rollback demonstrated.
- [x] Global rate limiting and concurrency coordination using Redis.
- [x] Independently deployable retrieval service.
- [x] Qdrant snapshot migration and persistent storage.
- [x] Prometheus pod discovery and persistent time-series storage.
- [x] Grafana, OpenTelemetry and Jaeger.
- [x] 22 tests passed at this milestone, including isolated Redis integration tests.

**Evidence:** 3 gateway replicas, 10 ready workload pods at the checkpoint, 2 bound PVCs, 2 original Qdrant points retained, global admission control and cross-service tracing.

**Limitation:** The actual Ollama model runtime remains on the host. Gateway replicas do not increase GPU capacity.

## Plan 02 — Knative Serving

**Goal:** Learn request-driven scaling and revision-based deployment of the existing gateway.

- [x] Knative Serving and Kourier.
- [x] Scale-to-zero on a sample service.
- [x] Concurrency autoscaling from 1 to 3 replicas.
- [x] Canary split and rollback (81/19 observed for an 80/20 configuration).
- [x] Real LLM gateway on Knative, including RAG and streaming.
- [x] Cold/warm gateway benchmark.
- [x] Prometheus discovery, Grafana comparison and tracing.
- [x] Shared Redis admission across both gateway types.
- [x] Default regression suite: 15 passed, 7 opt-in Redis tests skipped; dependency check clean.
- [ ] Final review, documentation and branch merge confirmed.

**Evidence:** Cold gateway TTFT 1896.20 ms, warm gateway TTFT 30.30 ms with the model kept warm; individual measured observations.

**Limitation:** Gateway activation and model loading are different phenomena. Scaling the gateway to zero does not unload host Ollama.

## Plan 03 — KServe

**Goal:** Manage real model workloads inside Kubernetes using a model-serving operator.

- [ ] Verify compatible versions and dependencies.
- [ ] Install the required KServe control plane in Standard mode.
- [ ] Deploy a small CPU scikit-learn Iris model as an InferenceService.
- [ ] Verify artifact loading, runtime readiness and correct predictions.
- [ ] Benchmark request latency, throughput and recovery.
- [ ] Integrate an optional prediction route and observability into the platform.
- [ ] Compare Standard and Knative deployment models; optional supported Knative lab.
- [ ] Document reproducible results and review changes.

**Completion criteria:** Correct model predictions from a Kubernetes-hosted runtime, successful recovery, measured results, and no regression to existing inference routes.

## Plan 04 — GPU Infrastructure

**Goal:** Understand accelerator resources and scheduling independently of a particular LLM runtime.

- [ ] Learn GPU memory, utilization, bandwidth, compute and model memory requirements.
- [ ] Identify viable GPU exposure from Windows/WSL2 or a separate Linux/cloud environment.
- [ ] Validate driver, runtime and device support for the actual hardware.
- [ ] Learn GPU device plugins, extended resources, node labels, taints and tolerations.
- [ ] Schedule a small GPU workload and measure GPU utilization if a supported environment is available.
- [ ] Study GPU sharing and isolation (vendor/hardware dependent).
- [ ] Document constraints and compare local AMD and a supported NVIDIA environment where available.

**Completion criteria:** Verified GPU workload placement and accelerator access on a supported environment, or an explicit blocked status with a verified alternative plan.

Do not assume that Docker Desktop Kubernetes can expose the RX 9060 XT through a supported device plugin. No new GPU or paid cloud instance is assumed.

## Plan 05 — High-Performance LLM Serving

**Goal:** Operate and measure a production-oriented model runtime, not merely call an LLM API.

- [ ] Select a supported vLLM environment and model.
- [ ] Run the model server independently and verify the inference contract.
- [ ] Learn prefill/decode, KV cache, continuous batching and memory limits.
- [ ] Compare controlled workloads across available backends with equivalent model/configuration where practical.
- [ ] Benchmark concurrency and prompt-length sweeps, TTFT, TPOT, throughput, goodput and GPU memory.
- [ ] Integrate a configurable model backend with the existing gateway.
- [ ] Examine GPU-aware serving deployment and model readiness.
- [ ] Document capacity limits, quality/performance trade-offs and operational procedures.

**Completion criteria:** A verified serving runtime, repeatable performance experiments, identified bottlenecks and a documented gateway integration. If hardware compatibility blocks vLLM, do not claim this milestone completed.

## Plan 06 — Cloud AI Infrastructure

**Goal:** Transfer the platform to a reproducible cloud environment with secure, cost-aware deployment.

- [ ] Design the AWS network, IAM roles, private networking and access strategy.
- [ ] Provision infrastructure with Terraform: VPC, EKS or a justified alternative, registry and model artifact storage.
- [ ] Build and publish versioned images with CI/CD.
- [ ] Configure Kubernetes secrets, least-privilege identity, TLS and ingress.
- [ ] Deploy appropriate durable data services and backup/restore procedures.
- [ ] Deploy a CPU baseline before considering an explicitly authorized GPU node.
- [ ] Smoke-test model serving, RAG, telemetry and application recovery.
- [ ] Record infrastructure costs, teardown steps and limitations.

**Completion criteria:** Reproducible infrastructure definitions, a verified deployment, documented operational access, successful smoke tests and an explicit cleanup procedure.

Confirm cloud budget, region, quotas, permissions and available credentials before creating billable infrastructure.

## Plan 07 — Production Reliability

**Goal:** Demonstrate operational maturity under realistic traffic and failures.

- [ ] Define SLIs/SLOs for availability, TTFT, output latency and goodput.
- [ ] Separate successful response latency from rejected or failed requests.
- [ ] Run steady-state, ramp and burst experiments; identify saturation.
- [ ] Tune admission control, fairness, queues, backpressure and timeouts.
- [ ] Harden distributed coordination (lease behavior, Redis failure modes, ownership).
- [ ] Configure meaningful autoscaling signals and resource budgets.
- [ ] Implement alerting, burn-rate rules and operational runbooks.
- [ ] Exercise upstream failure, pod replacement, rollback and restoration.
- [ ] Review authentication, authorization, TLS, network access and secrets.
- [ ] Produce a final benchmark report, architecture diagram and portfolio demo.

**Completion criteria:** Measured SLO behavior, documented failure recovery, repeatable experiments, evidence-based capacity recommendations and clearly stated remaining production risks.

## Scope boundaries

The core project is an AI inference **infrastructure** platform, not a feature-heavy RAG application. RAG is a practical multi-service workload for testing the infrastructure.

Kafka, MCP, agent frameworks, complex fine-tuning pipelines and Kubernetes service meshes are optional extensions only when a real requirement justifies them. Avoid adding technologies simply to increase the number of tools in the portfolio.

## How to work on each plan

1. Start from a reviewed baseline and create a feature branch.
2. Establish environment prerequisites and choose pinned versions.
3. Implement one checkpoint at a time.
4. Record actual results, failures and troubleshooting decisions.
5. Run existing regression tests before declaring success.
6. Update documentation, export useful monitoring dashboards, review and commit.
7. Merge only after verification and update this roadmap.

Do not rebuild the existing project, erase persistent volumes, or change unrelated working services merely to start a new plan.

## Documentation index

- [Architecture](architecture.md) — system design, service boundaries and trade-offs.
- [Runbook](runbook.md) — reproducible operational procedures and recovery.
- [Handoff](handoff.md) — current working state, blockers and next actions.
- [Plan 01](plans/plan-01-distributed-platform.md) — distributed platform evidence.
- [Plan 02](plans/plan-02-knative-serving.md) — serverless serving evidence.
- [Plan 03](plans/plan-03-kserve.md) — next implementation plan.

Create later plan documents when their implementation starts. Keep this roadmap as the high-level progress tracker; detailed commands, benchmark tables and experiment evidence belong in the individual plans.
