import json
import unittest
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from functools import partial
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx

import app as gateway
from ingest import COLLECTION_URL, EMBEDDING_MODEL, ingest, main


QUESTION = "What happens when all inference slots are busy?"
CHUNK_TEXT = "Load shedding protects the server when its inference slots are busy."
VECTOR = [0.6, 0.8]
COLLECTION_PATH = httpx.URL(COLLECTION_URL).path


class IngestionTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.document = Path(directory) / "capacity.txt"
        self.document.write_text(CHUNK_TEXT, encoding="utf-8")
        self.schema = None
        self.writes = []
        self.client = self.enterContext(
            httpx.Client(transport=httpx.MockTransport(self.handle_request))
        )

    def handle_request(self, request):
        route = request.method, request.url.path
        if route == ("POST", "/api/embed"):
            body = json.loads(request.content)
            self.assertEqual(body["model"], EMBEDDING_MODEL)
            self.assertEqual(body["input"], [CHUNK_TEXT])
            return httpx.Response(200, json={"embeddings": [VECTOR]})

        if route == ("GET", COLLECTION_PATH):
            if self.schema is None:
                return httpx.Response(404)
            config = {"params": {"vectors": self.schema}}
            return httpx.Response(200, json={"result": {"config": config}})

        if route == ("PUT", COLLECTION_PATH):
            self.assertIsNone(self.schema)
            self.schema = json.loads(request.content)["vectors"]
            return httpx.Response(200, json={"result": True})

        if route == ("PUT", f"{COLLECTION_PATH}/points"):
            self.assertEqual(request.url.params["wait"], "true")
            self.writes.append(json.loads(request.content)["points"])
            return httpx.Response(200, json={"result": {"status": "completed"}})

        self.fail(f"Unexpected request {route}")

    def test_ingesting_the_same_file_reuses_point_ids(self):
        self.assertEqual(ingest(self.client, self.document), (1, 2))
        self.assertEqual(ingest(self.client, self.document), (1, 2))
        self.assertEqual(self.schema, {"size": 2, "distance": "Cosine"})

        first_write, second_write = self.writes
        self.assertEqual(first_write, second_write)
        [point] = first_write
        self.assertTrue(point["id"])
        self.assertEqual(point["vector"], VECTOR)
        self.assertEqual(point["payload"]["text"], CHUNK_TEXT)
        self.assertEqual(point["payload"]["source"], self.document.name)
        self.assertEqual(point["payload"]["chunk_index"], 0)

    def test_refuses_to_write_to_an_incompatible_collection(self):
        self.schema = {"size": 3, "distance": "Cosine"}
        with self.assertRaisesRegex(ValueError, "must use"):
            ingest(self.client, self.document)
        self.assertEqual(self.writes, [])

    def test_cli_indexes_each_document_in_order(self):
        second = self.document.with_name("second.txt")
        second.write_text(CHUNK_TEXT, encoding="utf-8")

        with (
            patch("sys.argv", ["ingest.py", str(self.document), str(second)]),
            patch("ingest.httpx.Client", return_value=nullcontext(self.client)),
            redirect_stdout(StringIO()) as output,
        ):
            main()

        self.assertEqual(
            [points[0]["payload"]["source"] for points in self.writes],
            [self.document.name, second.name],
        )
        self.assertIn(str(self.document), output.getvalue().splitlines()[0])
        self.assertIn(str(second), output.getvalue().splitlines()[1])

    def test_cli_stops_at_a_failed_document_and_reports_its_path(self):
        missing = self.document.with_name("missing.txt")
        args = ["ingest.py", str(self.document), str(missing), str(self.document)]

        with (
            patch("sys.argv", args),
            patch("ingest.httpx.Client", return_value=nullcontext(self.client)),
            redirect_stdout(StringIO()) as output,
            redirect_stderr(StringIO()) as errors,
            self.assertRaises(SystemExit) as raised,
        ):
            main()

        self.assertEqual(raised.exception.code, 1)
        self.assertEqual(len(self.writes), 1)
        self.assertIn(str(self.document), output.getvalue())
        self.assertIn(str(missing), errors.getvalue())


class AskTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.calls = []
        self.query_status = 200
        self.source = {
            "id": "test-point",
            "score": 0.65,
            "source": "capacity.txt",
            "chunk_index": 0,
            "text": CHUNK_TEXT,
        }
        self.matches = [{
            "id": self.source["id"],
            "score": self.source["score"],
            "payload": {
                key: self.source[key] for key in ("source", "chunk_index", "text")
            },
        }]

        self.client = await self.enterAsyncContext(
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=gateway.app),
                base_url="http://test",
            )
        )
        transport = httpx.MockTransport(self.handle_request)
        self.enterContext(patch.object(
            gateway.httpx, "Client", partial(httpx.Client, transport=transport)
        ))
        self.enterContext(patch.object(
            gateway.httpx, "AsyncClient", partial(httpx.AsyncClient, transport=transport)
        ))
        self.enterContext(patch.object(gateway.app, "middleware_stack", None))

        # Run the mocked retrieval inline so tests do not depend on thread scheduling.
        async def run_inline(function, *args):
            return function(*args)

        self.enterContext(patch.object(gateway, "run_in_threadpool", run_inline))

    def handle_request(self, request):
        path = request.url.path
        self.calls.append(path)
        body = json.loads(request.content)
        if path == "/api/embed":
            self.assertEqual(body["model"], EMBEDDING_MODEL)
            self.assertEqual(body["input"], [QUESTION])
            return httpx.Response(200, json={"embeddings": [VECTOR]})

        if path == f"{COLLECTION_PATH}/points/query":
            self.assertEqual(body["query"], VECTOR)
            self.assertTrue(body["with_payload"])
            return httpx.Response(self.query_status, json={"result": {"points": self.matches}})

        if path == "/api/generate":
            self.assertIn(QUESTION, body["prompt"])
            self.assertIn(CHUNK_TEXT, body["prompt"])
            return httpx.Response(200, json={
                "response": CHUNK_TEXT, "eval_count": 12, "total_duration": 1_000_000,
            })

        self.fail(f"Unexpected request {path}")

    async def test_ask_returns_the_answer_and_its_source(self):
        response = await self.client.post("/ask", json={"question": QUESTION})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"answer": CHUNK_TEXT, "sources": [self.source]})
        self.assertEqual(
            self.calls, ["/api/embed", f"{COLLECTION_PATH}/points/query", "/api/generate"]
        )

    async def test_ask_skips_generation_when_there_are_no_matches(self):
        self.matches = []
        response = await self.client.post("/ask", json={"question": QUESTION})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"answer": gateway.NO_CONTEXT_ANSWER, "sources": []})
        self.assertNotIn("/api/generate", self.calls)

    async def test_ask_reports_a_missing_collection(self):
        self.query_status = 404
        response = await self.client.post("/ask", json={"question": QUESTION})
        self.assertEqual(response.status_code, 503)
        self.assertIn("Run ingestion", response.json()["detail"])
        self.assertNotIn("/api/generate", self.calls)

    async def test_ask_rejects_a_blank_question_before_calling_upstreams(self):
        response = await self.client.post("/ask", json={"question": "   "})
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.calls, [])
