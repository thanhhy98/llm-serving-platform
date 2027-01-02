# Plan 03 — Kubernetes-native Model Serving with KServe

**Status:** Planned — implementation and experiments not yet started.  
**Prerequisite:** Plan 02 (Knative Serving) reviewed and merged, or a known-good baseline commit.  
**Target environment:** Windows 11, Git Bash, Docker Desktop Kubernetes v1.34.1, existing Knative v1.23.2 and Kourier, AMD RX 9060 XT 16 GB.

## Objective

Move beyond deploying an application gateway and learn how a model-serving operator manages actual model workloads through declarative Kubernetes resources.

Build a small CPU model-serving experiment first. Integrate it with the existing inference platform only after proving that the model server works independently. GPU-backed LLM migration is a later milestone, not an assumed outcome of installing KServe.

## Learning outcomes

- Explain the difference between a Kubernetes Deployment, Knative Service and KServe InferenceService.
- Understand reconciliation, CRDs, model runtimes, model artifact loading and readiness.
- Deploy an actual model and validate its inference API.
- Distinguish model serving from gateway routing and RAG orchestration.
- Measure loading, inference latency, failures and scaling behavior without confusing those with GPU capacity.
- Explain when Standard or Knative deployment mode is appropriate.

## Architecture goal

```mermaid
flowchart LR
    C[Client] --> G[Existing inference gateway]
    G --> R[(Redis admission control)]
    G --> T[Existing retrieval service]
    T --> Q[(Qdrant)]
    T --> O[Host Ollama embeddings]
    G --> O2[Host Ollama generation]
    G -. optional new prediction route .-> M[KServe predictor Service]
    subgraph K8s[Kubernetes model-serving workload]
      I[InferenceService] --> K[KServe controller reconciliation]
      K --> M
      M --> W[CPU model runtime]
      A[Model artifact storage] --> W
    end
```

KServe manages the model server through its controller. The controller is not itself the inference dataplane. The existing gateway, Knative gateway, retrieval, Redis, Qdrant and host Ollama remain operational.

## Implementation strategy

Start with **Standard mode and a small CPU scikit-learn Iris model**, ideally a model artifact from the user's earlier Iris project if compatible. This isolates KServe model lifecycle concepts from AMD GPU runtime compatibility and additional serverless ingress dependencies. If no compatible artifact is available, train a small local Iris classifier and record its training dependencies.

Compare Standard and Knative modes. An actual Knative-mode predictor experiment is optional and requires a supported combination of KServe, Knative and ingress. Do not reconfigure the currently working Kourier setup merely to make the optional exercise work.

The exact KServe release, Helm values, runtime names, protocol and model storage method must be chosen and verified at implementation time. Current documentation varies by release; do not blindly install latest or execute an all-in-one dependency script.

## Checkpoint 1 — Preflight and compatibility

- [ ] Confirm Plan 02 is committed; start a feature branch from the intended baseline.
- [ ] Record Kubernetes, kubectl, Helm, node capacity and installed dependencies.
- [ ] Check existing admission webhooks, API resources, ingress classes and namespaces.
- [ ] Select a pinned KServe release using its version-specific installation documentation.
- [ ] Confirm cert-manager and ingress/Gateway API dependencies for the selected mode.
- [ ] Check the existing storage classes and verify the Qdrant backup is retained.

Read-only preflight commands:

```bash
git status --short
git branch --show-current
kubectl config current-context
kubectl version
kubectl get nodes
kubectl top nodes
kubectl get ns
kubectl get crd | grep -E 'kserve|serving.knative|cert-manager|gateway.networking' || true
kubectl get ingressclass
kubectl get storageclass
kubectl -n knative-serving get deployments
kubectl -n kourier-system get deployments
kubectl -n llm-serving get deployments,statefulsets,pods,pvc
helm version
```

Run on docker-desktop only. If Helm is missing, record that result and install it through a supported Windows method later. Do not reset the cluster, delete namespaces, or overwrite Plan 02 resources.

**Pass criteria:** A compatible version and dependency plan is documented; current workloads are healthy; remaining resources are sufficient.

## Checkpoint 2 — Install KServe control plane

- [ ] Install only required missing dependencies, with pinned versions.
- [ ] Choose Standard mode for the first experiment.
- [ ] Install KServe CRDs, controller and required resources using the selected release's guide.
- [ ] Verify controller readiness and API discovery.
- [ ] Recheck Plan 01/02 workloads and the original RAG endpoint.

Validation (discover actual namespace and deployment names from the installation):

```bash
kubectl api-resources --api-group=serving.kserve.io
kubectl get crd | grep serving.kserve.io
kubectl get pods -A | grep -E 'kserve|cert-manager'
kubectl -n llm-serving get deployments,statefulsets,pvc
```

**Pass criteria:** Controller healthy, InferenceService and runtime APIs available, existing platform unaffected.

## Checkpoint 3 — Model artifact and runtime

- [ ] Create a dedicated kserve-lab namespace.
- [ ] Choose a compatible CPU scikit-learn runtime and inference protocol (V1 or V2).
- [ ] Prepare or reuse a trusted Iris model artifact (model.joblib).
- [ ] Record the model version, training/runtime library versions and artifact checksum.
- [ ] Select storage reachable by the predictor, e.g. a supported PVC or object-store URI for the chosen release. Confirm access permissions and model path.
- [ ] Deploy an InferenceService with explicit runtime/resource settings as supported by the release.

Suggested initial development resource requests: 100–250m CPU and 256–512 MiB memory, adjusted after observing actual usage. These are starting values, not validated runtime requirements.

Use only trusted serialized artifacts: loading pickle/joblib from unknown sources can execute arbitrary code.

**Pass criteria:** The actual model artifact is loaded inside the Kubernetes predictor, not merely forwarded to host Ollama.

## Checkpoint 4 — Validate reconciliation and prediction

- [ ] Wait for InferenceService readiness.
- [ ] Inspect generated Deployment, Service, pods, owner references and condition messages.
- [ ] Inspect artifact initialization/model-loading logs; locate the runtime container.
- [ ] Forward the actual predictor Service locally or use an approved ingress path.
- [ ] Submit known Iris feature vectors using the selected V1/V2 contract.
- [ ] Compare prediction results with the original local model on a known fixture.
- [ ] Test an invalid input and document the returned status/error.

Example inspection:

```bash
kubectl -n kserve-lab get inferenceservice
kubectl -n kserve-lab describe inferenceservice iris
kubectl -n kserve-lab get deployments,pods,svc
kubectl -n kserve-lab get events --sort-by=.lastTimestamp
```

After the runtime and resource names are known, use the matching API request body from version-specific documentation. Do not mix V1 and V2 payloads.

**Pass criteria:** A ready model server returns a correct prediction; the request and result are reproducible; the controller-created resources are understood.

## Checkpoint 5 — Performance and failure behavior

- [ ] Measure first inference after readiness, then warm repeated inference.
- [ ] Separately record pod creation-to-ready/model-loading time; do not call an unloaded model ready.
- [ ] Compare concurrency 1, 2 and 4 using a small repeatable workload.
- [ ] Record success rate, p50 and p95 end-to-end latency and requests/second.
- [ ] Remove a lab predictor pod (not a PVC) and verify controller/pod recovery.
- [ ] Test a bad model URI or incompatible model using a separate disposable InferenceService.
- [ ] Restore a healthy state and confirm known prediction still works.

Use enough completed requests for percentile comparisons (target at least 100 per steady-state case if stable). Label low-sample and cold-start observations explicitly. TTFT and TPOT are meaningful for streaming token generation, not a simple classifier; use request latency for Iris.

| Experiment          | Samples | Success rate | p50 ms | p95 ms | Requests/s | Notes |
| ------------------- | ------: | -----------: | -----: | -----: | ---------: | ----- |
| Warm, concurrency 1 |     TBD |          TBD |    TBD |    TBD |        TBD |       |
| Warm, concurrency 2 |     TBD |          TBD |    TBD |    TBD |        TBD |       |
| Warm, concurrency 4 |     TBD |          TBD |    TBD |    TBD |        TBD |       |

| Lifecycle event                  | Measured time | Evidence |
| -------------------------------- | ------------- | -------- |
| Predictor creation to ready      | TBD           |          |
| First prediction after readiness | TBD           |          |
| Predictor recovery               | TBD           |          |

**Pass criteria:** Reproducible predictions, measured behavior, documented failure and successful recovery.

## Checkpoint 6 — Platform integration and observability

- [ ] Add an explicit optional prediction route to the existing gateway or a small dedicated adapter; do not replace /generate or /ask.
- [ ] Configure the KServe endpoint via environment variable, not a hardcoded pod IP. Keep the route disabled by default when the lab predictor is absent.
- [ ] Apply existing admission controls intentionally to the new route; document whether CPU prediction shares or has a separate capacity budget.
- [ ] Map timeout/unavailable/invalid responses to an explicit API contract.
- [ ] Add mocked HTTP contract tests and one live integration check.
- [ ] Inspect runtime metrics availability; if absent, use gateway metrics or an explicit instrumentation layer.
- [ ] Verify outbound tracing and latency metrics for the new route.
- [ ] Re-run gateway/retrieval tests, isolated Redis tests and existing RAG smoke tests.

**Pass criteria:** Model remains independently callable; optional platform integration works and does not regress existing endpoints. No claim of internal model spans unless the runtime actually exports them.

## Checkpoint 7 — Compare deployment modes

| Capability                          | Standard                                            | Knative                                           |
| ----------------------------------- | --------------------------------------------------- | ------------------------------------------------- |
| Workload lifecycle                  | Kubernetes-native deployment resources              | Knative Service/revision resources                |
| HTTP request-driven scale from zero | Not assumed; verify selected release and autoscaler | Supported by compatible Knative setup             |
| Traffic and rollout approach        | Kubernetes / configured networking mechanisms       | Knative revision traffic routing                  |
| Initial lab recommendation          | CPU model and simple debugging                      | Optional second experiment                        |
| Future GPU LLM serving              | Preferred starting point for stable GPU allocation  | Evaluate only if a supported use case requires it |

- [ ] Explain mode trade-offs using the earlier Plan 02 cold-start data.
- [ ] Optionally deploy a second CPU predictor in Knative mode if compatibility and resources permit.
- [ ] If optional experiment is skipped, record why; do not claim scale-to-zero for the Standard-mode predictor.

## Checkpoint 8 — Document and close

Suggested repository additions (actual names may be adjusted to the selected release):

```text
k8s/kserve/
  namespace.yaml
  iris-inferenceservice.yaml
  optional-runtime.yaml
docs/plans/plan-03-kserve.md
tests/test_prediction.py
benchmarks/kserve/
```

- [ ] Record pinned versions, model checksum, setup commands and rollback instructions.
- [ ] Save test output, benchmark results and screenshots or trace evidence.
- [ ] Update README and architecture diagram with actual implemented components.
- [ ] Verify all existing services and PVCs remain healthy.
- [ ] Review and commit the feature branch; merge after verification.

## Definition of done

Plan 03 is complete when the CPU predictor is deployed via KServe, serves correct predictions from a real model artifact, demonstrates reconciliation and recovery, has documented benchmark results, and does not regress the existing platform. Integration and observability are required; the second Knative-mode experiment may be explicitly deferred.

No milestone is marked completed until the relevant command output or experiment is observed.

## Deliberately out of scope

- Installing ROCm or CUDA blindly on Windows/WSL2 or exposing unsupported GPUs to pods.
- Replacing host Ollama with a GPU-backed production LLM server in this plan.
- Running a multi-node, HA production cluster.
- Installing KServe generative serving components or llm-d without a separate verified requirement.
- Cloud deployment, Terraform provisioning, Kafka or MCP integration.

Plan 04 will investigate GPU infrastructure and scheduling; Plan 05 will focus on high-performance LLM runtimes. This keeps Plan 03 achievable on the current desktop.

## Official reference material

Consult the documentation for the release selected in Checkpoint 1, rather than mixing versions:

- [KServe releases](https://github.com/kserve/kserve/releases)
- [KServe required dependencies](https://kserve.github.io/website/docs/install/dependencies)
- [KServe Standard mode documentation, v0.16](https://kserve.github.io/website/docs/0.16/admin-guide/kubernetes-deployment)
- [KServe Knative mode compatibility matrix, v0.16](https://kserve.github.io/website/docs/0.16/admin-guide/serverless)
- [KServe scikit-learn model serving](https://kserve.github.io/website/docs/model-serving/predictive-inference/frameworks/sklearn)

The versioned v0.16 pages illustrate the mode differences; they are not a recommendation to install that version. Verify the selected release independently.

## Implementation Results

### Environment

- Kubernetes v1.34.1
- Helm v3.22.2
- cert-manager v1.22.0
- KServe v0.21.0
- Deployment mode: Standard
- Automatic ingress creation: Disabled

### Model Serving

- Model: Iris SVC classifier
- Runtime: `kserve/sklearnserver:v0.21.0`
- Scikit-learn: 1.5.2
- Joblib: 1.5.3
- Storage: 1 GiB PersistentVolumeClaim
- Protocol: KServe V1
- Model checksum: `6ec3b7b0b99429228de3ddceb6373f0038fa1fbcbcd9019c577a2e09e4d95cdb`

### Verification Results

| Experiment                  | Result                         |
| --------------------------- | ------------------------------ |
| KServe controller           | Ready                          |
| Webhook certificate         | Ready                          |
| Serving runtimes registered | 14                             |
| Model artifact integrity    | SHA-256 matched                |
| Predictor deployment        | Running                        |
| Single prediction           | `[0]`                          |
| Batch prediction            | `[0,1,2]`                      |
| Predictor pod replacement   | Successful                     |
| Prediction after recovery   | Successful, manually confirmed |

### Key Learnings

- Kubernetes Operators reconcile workloads using declarative custom resources.
- InferenceService separates model-serving configuration from infrastructure implementation.
- ServingRuntime defines how a model is loaded and executed.
- Persistent storage enables model reuse after predictor replacement.
- KServe Standard mode can operate without Knative-based model serving.
- Single-replica recovery does not guarantee uninterrupted availability.

### Deferred Work

Extended Iris benchmarking, gateway integration and additional Knative-mode predictor experiments are deferred to prioritize GPU infrastructure and high-performance LLM serving.

### Next Milestone

Plan 04 — GPU Infrastructure and Accelerator Scheduling.
