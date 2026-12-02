"""Isolated API and FAISS regression tests; no external model or Groq calls."""

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

import httpx
import numpy as np
from fastapi.testclient import TestClient
from groq import RateLimitError

with patch.dict("os.environ", {"GROQ_API_KEY": "local-regression-tests", "DEVASSIST_INDEX_PATH": ""}):
    import chat
    import document_store
    import rag
    from llm import budget_references
    from main import app


class FixedEmbeddings:
    words = ("decorator", "postgresql", "typescript")

    def get_embedding_dimension(self):
        return len(self.words)

    def encode(self, texts, **kwargs):
        return np.array(
            [[float(word in text.lower()) for word in self.words] for text in texts],
            dtype=np.float32,
        )


class DocumentTests(unittest.TestCase):
    def setUp(self):
        self.stack = self.enterContext(tempfile.TemporaryDirectory())
        self.store = Path(self.stack) / "documents.sqlite3"
        self.enterContext(patch.object(document_store, "INDEX_PATH", self.store))
        self.enterContext(patch.multiple(
            rag, vector_index=None, documents={}, indexed_chunks=[],
            embedding_model=FixedEmbeddings(), INDEX_PATH=self.store,
        ))
        self.client = self.enterContext(TestClient(app))

    def upload(self, name, content):
        response = self.client.post("/upload", files={"file": (name, content)})
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_upload_validation(self):
        for name, content, status in (
            ("bad.exe", b"text", 400),
            ("empty.txt", b" ", 400),
            ("invalid.md", b"\xff", 400),
            ("limit.txt", b"x" * (5 * 1024 * 1024), 413),
        ):
            with self.subTest(name=name):
                response = self.client.post("/upload", files={"file": (name, content)})
                self.assertEqual(response.status_code, status)
        self.assertEqual(self.client.get("/documents").json()["chunk_count"], 0)

    def test_chunk_boundaries(self):
        text = "".join(str(index % 10) for index in range(954))
        self.assertEqual(rag.chunk_text(text), [text[:500], text[450:950], text[900:]])

    def test_duplicate_filenames_delete_and_reload(self):
        first = self.upload("notes.txt", "Python decorator." * 41)
        second = self.upload("notes.txt", "PostgreSQL index.")
        third = self.upload("notes.md", "# TypeScript")
        self.assertEqual(first["status"], "success")
        self.assertEqual(first["filename"], "notes.txt")
        self.assertEqual(first["chunks_processed"], 2)
        self.assertNotEqual(first["document_id"], second["document_id"])
        self.assertEqual(len(rag.retrieve_context("PostgreSQL")), 3)
        self.assertEqual(rag.retrieve_context("PostgreSQL")[0]["document_id"], second["document_id"])
        deleted = self.client.delete(f"/documents/{first['document_id']}")
        self.assertEqual(deleted.json()["chunk_count"], 2)
        self.assertEqual(rag.vector_index.ntotal, 2)
        remaining = {chunk["document_id"] for chunk in rag.retrieve_context("decorator")}
        self.assertEqual(remaining, {second["document_id"], third["document_id"]})

        index, metadata, chunks = document_store.load_snapshot(rag.MODEL_NAME)
        self.assertEqual(index.ntotal, len(chunks))
        self.assertEqual(set(metadata), remaining)
        self.assertEqual(self.client.delete(f"/documents/{first['document_id']}").status_code, 404)
        self.assertEqual(self.client.delete("/documents").status_code, 400)
        self.assertEqual(self.client.delete("/documents?confirm=true").json()["document_count"], 0)
        self.assertEqual(document_store.load_snapshot(rag.MODEL_NAME), (None, {}, []))
        self.assertEqual(self.upload("after-clear.txt", "PostgreSQL index.")["chunks_processed"], 1)

    def test_failed_persistence_leaves_index_intact(self):
        original = self.upload("notes.txt", "PostgreSQL index.")
        with patch.object(rag, "save_snapshot", side_effect=OSError("fixture write error")):
            with self.assertLogs("uvicorn.error", level="ERROR") as logs:
                self.assertEqual(self.client.delete(f"/documents/{original['document_id']}").status_code, 500)
            self.assertIn("event=document_delete_failed", logs.output[0])
        self.assertEqual(rag.vector_index.ntotal, 1)
        self.assertEqual(rag.retrieve_context("PostgreSQL")[0]["document_id"], original["document_id"])

    def test_reference_budget_keeps_three_unicode_chunks(self):
        references = [
            {"document_id": str(index), "filename": f'notes "{index}".md', "text": "🐍" * 500}
            for index in range(3)
        ]
        result = budget_references(references)
        self.assertEqual(len(result), 3)
        self.assertLessEqual(len(json.dumps(result, ensure_ascii=False).encode()), 3500)
        for original, excerpt in zip(references, result):
            self.assertEqual(original["filename"], excerpt["filename"])
            self.assertTrue(original["text"].startswith(excerpt["text"].removesuffix("…")))
        self.assertEqual(budget_references(references[:1]), references[:1])


class ChatTests(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app))

    def test_legacy_stream_and_bad_payload(self):
        async def answer(*args, **kwargs):
            yield {"token": "Python", "status": "streaming"}

        with patch.object(chat, "generate_response", answer), patch.object(chat, "retrieve_context", return_value=[]):
            with self.client.websocket_connect("/ws/chat") as socket:
                socket.send_text("not json")
                self.assertEqual(socket.receive_json()["status"], "error")
                socket.send_json({"message": "Python"})
                self.assertEqual(socket.receive_json(), {"token": "Python", "status": "streaming"})
                self.assertEqual(socket.receive_json(), {"status": "done"})

    def test_rate_limit_legacy_and_retry_after(self):
        async def limited(*args, **kwargs):
            if False:
                yield
            response = httpx.Response(429, headers={"retry-after": "17"}, request=httpx.Request("POST", "https://example.invalid"))
            raise RateLimitError("Test", response=response, body=None)

        with patch.object(chat, "generate_response", limited), patch.object(chat, "retrieve_context", return_value=[]):
            with self.client.websocket_connect("/ws/chat") as socket:
                socket.send_json({"message": "Python"})
                self.assertEqual(socket.receive_json(), {
                    "status": "error", "message": "Traffic is high. Please wait 10 seconds before asking again.",
                })
                socket.send_json({"message": "Python", "options": {"metadata": True}})
                self.assertEqual(socket.receive_json()["status"], "metadata")
                self.assertIn("17 seconds", socket.receive_json()["message"])

    def test_disconnect_cancels_and_closes_the_stream(self):
        closed = Event()

        async def slow(*args, **kwargs):
            try:
                yield {"token": "Partial", "status": "streaming"}
                await asyncio.sleep(60)
            finally:
                closed.set()

        with patch.object(chat, "generate_response", slow), patch.object(chat, "retrieve_context", return_value=[]):
            with self.client.websocket_connect("/ws/chat") as socket:
                socket.send_json({"message": "Python"})
                self.assertEqual(socket.receive_json()["token"], "Partial")
            self.assertTrue(closed.wait(2))

    def test_chat_validation_and_timeout_error(self):
        async def timed_out(*args, **kwargs):
            if False:
                yield
            raise TimeoutError

        with patch.object(chat, "generate_response", timed_out):
            with self.client.websocket_connect("/ws/chat") as socket:
                socket.send_json({"message": "x" * 12001})
                self.assertIn("12,000", socket.receive_json()["message"])
                socket.send_json({"message": "Python", "options": {"memory_turns": 9}})
                self.assertEqual(socket.receive_json()["message"], "Invalid chat settings.")
                socket.send_json({"message": "Python", "options": {"rag": False}})
                self.assertEqual(socket.receive_json()["message"], "The response timed out. Please retry.")
