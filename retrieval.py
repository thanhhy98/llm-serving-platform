import httpx

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from ingest import COLLECTION_URL, embed_chunks
from fastapi.responses import Response

from prometheus_client import (
    Counter,
    Histogram,
    generate_latest,
    CONTENT_TYPE_LATEST,
)
from tracing import setup_tracing

app = FastAPI(title="Retrieval Service")

RETRIEVAL_LIMIT = 3

RETRIEVAL_REQUESTS = Counter(
    "retrieval_requests_total",
    "Total document retrieval requests",
    ["status_code"]
)

RETRIEVAL_DURATION = Histogram(
    "retrieval_duration_seconds",
    "Total document retrieval duration",
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30)
)

RETRIEVAL_STAGE_DURATION = Histogram(
    "retrieval_stage_duration_seconds",
    "Duration of individual retrieval stages",
    ["stage"],
    buckets=(0.001, 0.005, 0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 30)
)

class RetrieveRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    question: str = Field(min_length=1, max_length=400)


def retrieve_sources(question: str) -> list[dict]:
    upstream = "Ollama embeddings"

    try:
        with httpx.Client(timeout=30.0, trust_env=False) as client:

            with RETRIEVAL_STAGE_DURATION.labels(
                stage="embedding"
            ).time():
                [vector] = embed_chunks(client, [question])

            upstream = "Qdrant"

            with RETRIEVAL_STAGE_DURATION.labels(
                stage="vector_search"
            ).time():
                response = client.post(
                    f"{COLLECTION_URL}/points/query",
                    timeout=5.0,
                    json={
                        "query": vector,
                        "limit": RETRIEVAL_LIMIT,
                        "with_payload": True,
                    },
                )

            if response.status_code == 404:
                raise HTTPException(
                    503,
                    "Run ingestion to create the Qdrant collection"
                )

            matches = response.raise_for_status().json()["result"]["points"]

            return [
                {
                    "id": match["id"],
                    "score": match["score"],
                    "source": match["payload"]["source"],
                    "chunk_index": match["payload"]["chunk_index"],
                    "text": match["payload"]["text"],
                }
                for match in matches
            ]

    except httpx.TimeoutException:
        raise HTTPException(504, f"{upstream} timed out")

    except httpx.HTTPError:
        raise HTTPException(502, f"{upstream} request failed")

    except (ValueError, KeyError, TypeError):
        raise HTTPException(
            502,
            f"{upstream} returned an invalid response"
        )


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/retrieve")
def retrieve(body: RetrieveRequest):

    status_code = "500"

    try:
        with RETRIEVAL_DURATION.time():
            sources = retrieve_sources(body.question)

        status_code = "200"
        return {"sources": sources}

    except HTTPException as error:
        status_code = str(error.status_code)
        raise

    finally:
        RETRIEVAL_REQUESTS.labels(
            status_code=status_code
        ).inc()


@app.get("/metrics")
def metrics():
    return Response(
        content=generate_latest(),
        headers={"Content-Type": CONTENT_TYPE_LATEST}
    )

setup_tracing(app, "retrieval")