import json
import sqlite3
from collections import Counter
from contextlib import closing

import faiss
import numpy as np

from config import INDEX_PATH


def load_snapshot(model_name):
    if INDEX_PATH is None or not INDEX_PATH.exists() or INDEX_PATH.stat().st_size == 0:
        return None, {}, []

    with closing(sqlite3.connect(f"{INDEX_PATH.as_uri()}?mode=ro", uri=True)) as connection:
        row = connection.execute(
            "SELECT model, vectors, metadata FROM document_index WHERE id = 1"
        ).fetchone()
    if row is None or row[0] != model_name:
        raise ValueError("The document store does not match the configured embedding model.")

    documents, chunks = json.loads(row[2])
    row_counts = Counter(document_id for document_id, _ in chunks)
    if row_counts != {key: doc["chunks"] for key, doc in documents.items()}:
        raise ValueError("The stored document counts are inconsistent.")

    index = faiss.deserialize_index(np.frombuffer(row[1], dtype=np.uint8)) if row[1] is not None else None
    if (index is None and chunks) or (
        index is not None and (not isinstance(index, faiss.IndexFlatIP) or index.ntotal != len(chunks))
    ):
        raise ValueError("The stored FAISS index is inconsistent.")
    return index, documents, chunks


def save_snapshot(model_name, index, documents, chunks):
    if INDEX_PATH is None:
        return

    vectors = faiss.serialize_index(index).tobytes() if index is not None else None
    metadata = json.dumps([documents, chunks], ensure_ascii=False)
    INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(INDEX_PATH)) as connection, connection:
        connection.execute("PRAGMA secure_delete = ON")
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS document_index (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                model TEXT NOT NULL,
                vectors BLOB,
                metadata TEXT NOT NULL
            )
        """)
        connection.execute("""
            INSERT INTO document_index (id, model, vectors, metadata) VALUES (1, ?, ?, ?)
            ON CONFLICT (id) DO UPDATE SET
                model = excluded.model,
                vectors = excluded.vectors,
                metadata = excluded.metadata
        """, (model_name, vectors, metadata))
