import json
import unittest
from functools import partial
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

import retrieval


QUESTION = "Why is load shedding important?"
VECTOR = [0.6, 0.8] + [0.0] * 382

SOURCE = {
    "id": "3f1c9b2b-28a6-5353-8521-6aff6587db35",
    "score": 0.85,
    "source": "capacity.txt",
    "chunk_index": 0,
    "text": "Load shedding protects the inference server."
}


class RetrievalTests(unittest.TestCase):

    def setUp(self):
        self.calls = []
        self.query_status = 200
        self.embedding_status = 200
        self.timeout = False

        self.matches = [
            {
                "id": SOURCE["id"],
                "score": SOURCE["score"],
                "payload": {
                    "source": SOURCE["source"],
                    "chunk_index": SOURCE["chunk_index"],
                    "text": SOURCE["text"],
                },
            }
        ]

        self.client = self.enterContext(
            TestClient(retrieval.app)
        )

        transport = httpx.MockTransport(
            self.handle_request
        )

        self.enterContext(
            patch.object(
                retrieval.httpx,
                "Client",
                partial(httpx.Client, transport=transport),
            )
        )

    def handle_request(self, request):
        path = request.url.path
        self.calls.append(path)
        body = json.loads(request.content)

        if path == "/api/embed":
            if self.timeout:
                raise httpx.ReadTimeout(
                    "Embedding timed out",
                    request=request,
                )

            self.assertEqual(body["input"], [QUESTION])

            return httpx.Response(
                self.embedding_status,
                json={"embeddings": [VECTOR]},
            )

        if path.endswith("/points/query"):
            self.assertEqual(body["query"], VECTOR)
            self.assertTrue(body["with_payload"])

            return httpx.Response(
                self.query_status,
                json={
                    "result": {
                        "points": self.matches
                    }
                },
            )

        self.fail(f"Unexpected upstream request: {path}")

    def test_retrieval_returns_sources(self):
        response = self.client.post(
            "/retrieve",
            json={"question": QUESTION},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"sources": [SOURCE]},
        )

        self.assertEqual(len(self.calls), 2)

    def test_retrieval_returns_empty_matches(self):
        self.matches = []

        response = self.client.post(
            "/retrieve",
            json={"question": QUESTION},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"sources": []},
        )

    def test_retrieval_rejects_blank_question(self):
        response = self.client.post(
            "/retrieve",
            json={"question": "   "},
        )

        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.calls, [])

    def test_retrieval_reports_missing_collection(self):
        self.query_status = 404

        response = self.client.post(
            "/retrieve",
            json={"question": QUESTION},
        )

        self.assertEqual(response.status_code, 503)

    def test_retrieval_reports_embedding_failure(self):
        self.embedding_status = 500

        response = self.client.post(
            "/retrieve",
            json={"question": QUESTION},
        )

        self.assertEqual(response.status_code, 502)
        self.assertEqual(len(self.calls), 1)

    def test_retrieval_reports_qdrant_failure(self):
        self.query_status = 500

        response = self.client.post(
            "/retrieve",
            json={"question": QUESTION},
        )

        self.assertEqual(response.status_code, 502)

    def test_retrieval_reports_upstream_timeout(self):
        self.timeout = True

        response = self.client.post(
            "/retrieve",
            json={"question": QUESTION},
        )

        self.assertEqual(response.status_code, 504)


if __name__ == "__main__":
    unittest.main()