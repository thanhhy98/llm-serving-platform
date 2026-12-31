"""Index small UTF-8 text documents in the local Qdrant collection."""

import argparse
import json
import math
import os
from pathlib import Path
import textwrap
from uuid import NAMESPACE_URL, uuid5

import httpx


EMBEDDING_MODEL = "all-minilm:22m"
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
OLLAMA_EMBED_URL = f"{OLLAMA_URL}/api/embed"
QDRANT_URL = os.getenv("QDRANT_URL", "http://127.0.0.1:6333").rstrip("/")
COLLECTION = "documents_all_minilm_22m"
COLLECTION_URL = f"{QDRANT_URL}/collections/{COLLECTION}"
MAX_DOCUMENT_BYTES = 16 * 1024
CHUNK_CHARS = 200
EMBED_BATCH_SIZE = 8


def read_chunks(path: Path) -> list[str]:
    with path.open("rb") as file:
        data = file.read(MAX_DOCUMENT_BYTES + 1)
    if len(data) > MAX_DOCUMENT_BYTES:
        raise ValueError(f"Document exceeds {MAX_DOCUMENT_BYTES} bytes")

    text = " ".join(data.decode("utf-8-sig").split())
    if not text:
        raise ValueError("Document is empty")

    return textwrap.wrap(text, width=CHUNK_CHARS, break_on_hyphens=False)


def embed_chunks(client: httpx.Client, chunks: list[str]) -> list[list[float]]:
    vectors = []
    dimensions = None
    for start in range(0, len(chunks), EMBED_BATCH_SIZE):
        batch = chunks[start : start + EMBED_BATCH_SIZE]
        response = client.post(
            OLLAMA_EMBED_URL,
            json={"model": EMBEDDING_MODEL, "input": batch, "truncate": False},
        )
        embeddings = response.raise_for_status().json()["embeddings"]
        if not isinstance(embeddings, list) or len(embeddings) != len(batch):
            raise ValueError("Ollama did not return one embedding per chunk")

        for vector in embeddings:
            if not isinstance(vector, list) or not vector:
                raise ValueError("Ollama returned an empty or invalid embedding")
            if dimensions is None:
                dimensions = len(vector)
            if len(vector) != dimensions or not all(
                type(value) in (float, int) and math.isfinite(value)
                for value in vector
            ):
                raise ValueError("Ollama returned an invalid embedding")
        vectors.extend(embeddings)

    return vectors


def ensure_collection(client: httpx.Client, dimensions: int) -> None:
    expected = {"size": dimensions, "distance": "Cosine"}
    response = client.get(COLLECTION_URL)
    if response.status_code == 404:
        created = client.put(COLLECTION_URL, json={"vectors": expected})
        # A second ingestion process may have created the collection first.
        if created.status_code != 409:
            created.raise_for_status()
        response = client.get(COLLECTION_URL)

    params = response.raise_for_status().json()["result"]["config"]["params"]
    vectors = params["vectors"]
    if not isinstance(vectors, dict) or any(
        vectors.get(key) != value for key, value in expected.items()
    ):
        raise ValueError(f"Qdrant collection {COLLECTION} must use {expected}")


def ingest(client: httpx.Client, path: Path) -> tuple[int, int]:
    chunks = read_chunks(path)
    vectors = embed_chunks(client, chunks)
    dimensions = len(vectors[0])
    ensure_collection(client, dimensions)

    # Stable IDs make a retry of the same document overwrite the same points.
    document_id = uuid5(NAMESPACE_URL, json.dumps([COLLECTION, path.name, chunks]))
    points = [
        {
            "id": str(uuid5(document_id, str(index))),
            "vector": vector,
            "payload": {
                "document_id": str(document_id),
                "source": path.name,
                "chunk_index": index,
                "text": chunk,
            },
        }
        for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))
    ]
    response = client.put(
        f"{COLLECTION_URL}/points",
        params={"wait": "true"},
        json={"points": points},
    )
    result = response.raise_for_status().json()["result"]
    if result["status"] != "completed":
        raise ValueError("Qdrant did not confirm the write")

    return len(points), dimensions


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "documents", nargs="+", type=Path, metavar="DOCUMENT",
        help="Path to a UTF-8 text file. Pass paths in processing order.",
    )
    args = parser.parse_args()

    with httpx.Client(timeout=30.0, trust_env=False) as client:
        for document in args.documents:
            try:
                count, dimensions = ingest(client, document)
            except httpx.HTTPError as error:
                parser.exit(1, f"Ingestion failed for {document} at {error.request.url}: {error}\n")
            except (OSError, ValueError, KeyError, TypeError) as error:
                parser.exit(1, f"Ingestion failed for {document}: {error}\n")

            print(
                f"Indexed {count} chunk(s), {dimensions} dimensions each, "
                f"in {COLLECTION} from {document}",
                flush=True,
            )


if __name__ == "__main__":
    main()
