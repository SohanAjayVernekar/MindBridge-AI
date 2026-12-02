"""Account and workspace tests using temporary databases and local FAISS."""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

with patch.dict("os.environ", {"GROQ_API_KEY": "local-account-tests", "DEVASSIST_INDEX_PATH": ""}):
    import accounts
    import chat
    import document_store
    import rag
    from main import app
    from regression_tests import FixedEmbeddings


class AccountTests(unittest.TestCase):
    def setUp(self):
        storage = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.accounts_path = storage / "accounts.sqlite3"
        self.index_path = storage / "documents.sqlite3"
        self.enterContext(patch.multiple(accounts, ACCOUNTS_PATH=self.accounts_path, attempts={}))
        self.enterContext(patch.object(document_store, "INDEX_PATH", self.index_path))
        self.enterContext(patch.multiple(
            rag, vector_index=None, documents={}, indexed_chunks=[],
            embedding_model=FixedEmbeddings(), INDEX_PATH=self.index_path,
        ))
        self.client = self.enterContext(TestClient(app))
        self.other = self.enterContext(TestClient(app))
        self.password = "Fixture passphrase 41"

    def register(self, client, email):
        response = client.post("/auth/register", json={
            "name": "Workspace fixture", "email": email, "password": self.password,
        })
        self.assertEqual(response.status_code, 201)
        account = response.json()["account"]
        self.assertEqual(set(account), {"id", "name", "email"})
        return account

    def upload(self, client, filename, content):
        response = client.post("/upload", files={"file": (filename, content)})
        self.assertEqual(response.status_code, 200)
        return response.json()["document_id"]

    def test_registration_login_logout_and_cookie(self):
        self.assertIsNone(self.client.get("/auth/session").json()["account"])
        response = self.client.post("/auth/register", json={
            "name": "Local account", "email": "  TEST@example.invalid", "password": self.password,
        })
        self.assertEqual(response.status_code, 201)
        account = response.json()["account"]
        cookie = response.headers["set-cookie"]
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=strict", cookie)
        self.assertEqual(account["email"], "test@example.invalid")
        with closing(sqlite3.connect(self.accounts_path)) as db:
            salt, digest = db.execute("SELECT salt, password_hash FROM accounts").fetchone()
            self.assertEqual((len(salt), len(digest)), (16, 32))
            self.assertNotIn(self.password.encode(), digest)
        original = self.client.cookies[accounts.SESSION_COOKIE]
        self.assertEqual(self.client.get("/auth/session").json()["account"], account)
        self.assertEqual(self.client.post("/auth/logout").status_code, 200)
        self.other.cookies.set(accounts.SESSION_COOKIE, original)
        self.assertIsNone(self.other.get("/auth/session").json()["account"])
        self.assertEqual(self.client.post("/auth/login", json={
            "email": account["email"], "password": "Wrong password 45",
        }).status_code, 401)
        self.assertEqual(self.client.post("/auth/login", json={
            "email": account["email"], "password": self.password,
        }).json()["account"], account)
        self.assertNotEqual(self.client.cookies[accounts.SESSION_COOKIE], original)

    def test_document_listing_deletion_and_chat_retrieval_are_account_scoped(self):
        guest_id = self.upload(self.other, "guest.txt", "Python decorator.")
        first = self.register(self.client, "first@example.invalid")
        first_id = self.upload(self.client, "first.txt", "Python decorator " * 40)
        self.register(self.other, "other@example.invalid")
        other_id = self.upload(self.other, "other.txt", "Python decorator.")

        self.assertEqual([row["id"] for row in self.client.get("/documents").json()["documents"]], [first_id])
        self.assertEqual([row["id"] for row in self.other.get("/documents").json()["documents"]], [other_id])
        self.assertEqual(self.other.delete(f"/documents/{first_id}").status_code, 404)
        self.assertEqual(self.client.get("/documents", headers={"X-MindBridge-Workspace": "guest"}).status_code, 409)

        async def simulated_response(*args, **kwargs):
            yield {"status": "streaming", "token": "Test"}

        with patch.object(chat, "generate_response", simulated_response):
            with self.client.websocket_connect("/ws/chat") as socket:
                socket.send_json({"message": "Python?", "workspace_id": "guest"})
                self.assertEqual(socket.receive_json()["status"], "error")
                socket.send_json({"message": "Python decorator", "workspace_id": first["id"], "options": {"metadata": True}})
                self.assertEqual({source["document_id"] for source in socket.receive_json()["sources"]}, {first_id})
                self.assertEqual(socket.receive_json()["status"], "streaming")
                self.assertEqual(socket.receive_json()["status"], "done")

        self.assertEqual(self.client.delete("/documents?confirm=true").json()["document_count"], 0)
        self.assertEqual(self.other.get("/documents").json()["documents"][0]["id"], other_id)
        self.client.post("/auth/logout")
        self.assertEqual(self.client.get("/documents").json()["documents"][0]["id"], guest_id)
        index, metadata, _ = document_store.load_snapshot(rag.MODEL_NAME)
        self.assertEqual(index.ntotal, 2)
        self.assertEqual(set(metadata), {guest_id, other_id})

    def test_browser_origin_and_sign_in_rate_limit(self):
        data = {"email": "fixture@example.invalid", "password": self.password}
        self.assertEqual(self.client.post("/auth/login", json=data, headers={"Origin": "http://external.invalid"}).status_code, 403)
        with patch.object(accounts, "AUTH_LIMIT", 1):
            self.assertEqual(self.client.post("/auth/login", json=data).status_code, 401)
            self.assertEqual(self.client.post("/auth/login", json=data).status_code, 429)
