
from io import BytesIO
from pathlib import Path
from threading import Lock
from uuid import uuid4

import faiss
import numpy as np
from pypdf import PdfReader
from sentence_transformers import SentenceTransformer
from config import INDEX_PATH
from document_store import load_snapshot, save_snapshot


CHUNK_SIZE = 500
CHUNK_OVERLAP = 50
TOP_K = 3

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"

embedding_model = None
vector_index, documents, indexed_chunks = load_snapshot(MODEL_NAME)

lock = Lock()


def initialize_model():
    global embedding_model

    if embedding_model is None:
        model = SentenceTransformer(
            MODEL_NAME,
            device="cpu"
        )
        if vector_index is not None and vector_index.d != model.get_embedding_dimension():
            raise ValueError("The stored embedding dimension differs from the local model.")
        embedding_model = model


def _publish(index, metadata, chunks):
    global vector_index, documents, indexed_chunks

    # Commit persistence before publishing the new in-memory state.
    save_snapshot(MODEL_NAME, index, metadata, chunks)
    vector_index, documents, indexed_chunks = index, metadata, chunks


def extract_text(filename, content):

    extension = Path(filename).suffix.lower()

    if extension == ".pdf":

        try:
            reader = PdfReader(BytesIO(content))

            text = "\n".join(
                page.extract_text() or ""
                for page in reader.pages
            )

        except Exception as error:
            raise ValueError(
                "Unable to read this PDF."
            ) from error

    elif extension in [".txt", ".md"]:

        try:
            text = content.decode("utf-8-sig")

        except UnicodeDecodeError as error:
            raise ValueError(
                "Please upload a UTF-8 text file."
            ) from error

    else:
        raise ValueError("Unsupported file format.")

    return text.strip()


def chunk_text(text):

    chunks = []
    start = 0

    while start < len(text):

        end = min(start + CHUNK_SIZE, len(text))

        chunks.append(text[start:end])

        if end == len(text):
            break

        start = end - CHUNK_OVERLAP

    return chunks


def add_document(filename, content, owner=None):

    text = extract_text(filename, content)

    if not text:
        raise ValueError(
            "No readable text found in the document."
        )

    chunks = chunk_text(text)

    with lock:

        initialize_model()

        embeddings = embedding_model.encode(
            chunks,
            normalize_embeddings=True,
            convert_to_numpy=True
        )

        embeddings = np.ascontiguousarray(
            embeddings, dtype=np.float32
        )

        document_id = str(uuid4())
        document = {"id": document_id, "filename": filename, "chunks": len(chunks)}
        rows = [(document_id, chunk) for chunk in chunks]
        if vector_index is None:
            index = faiss.IndexFlatIP(embedding_model.get_embedding_dimension())
        else:
            index = faiss.clone_index(vector_index) if INDEX_PATH is not None else vector_index
        metadata = {**documents, document_id: {**document, "owner": owner}}
        updated_rows = [*indexed_chunks, *rows]
        index.add(embeddings)
        _publish(index, metadata, updated_rows)
        return document.copy()


def _document_snapshot(owner):
    scope = [
        {key: value for key, value in document.items() if key != "owner"}
        for document in documents.values() if document.get("owner") == owner
    ]
    return {
        "documents": scope,
        "document_count": len(scope),
        "chunk_count": sum(document["chunks"] for document in scope),
    }


def list_documents(owner=None):
    with lock:
        return _document_snapshot(owner)


def _remove_documents(ids):
    if not ids:
        return
    metadata = {key: doc for key, doc in documents.items() if key not in ids}
    if not metadata:
        _publish(None, {}, [])
        return

    positions = []
    remaining = []
    for index, row in enumerate(indexed_chunks):
        if row[0] in ids:
            positions.append(index)
        else:
            remaining.append(row)

    # IndexFlat compacts row numbers in order after removing vectors.
    index = faiss.clone_index(vector_index) if INDEX_PATH is not None else vector_index
    index.remove_ids(np.asarray(positions, dtype=np.int64))
    _publish(index, metadata, remaining)


def delete_document(document_id, owner=None):
    with lock:
        document = documents.get(document_id)
        if document is None or document.get("owner") != owner:
            return None
        _remove_documents({document_id})
        return _document_snapshot(owner)


def clear_documents(owner=None):
    with lock:
        _remove_documents({key for key, doc in documents.items() if doc.get("owner") == owner})
        return _document_snapshot(owner)


def retrieve_context(question, history=None, owner=None):

    with lock:

        if vector_index is None or vector_index.ntotal == 0:
            return []

        rows = [
            index for index, (document_id, _) in enumerate(indexed_chunks)
            if documents[document_id].get("owner") == owner
        ]
        if not rows:
            return []

        initialize_model()
        queries = [question]
        if history:
            recent_user_questions = [item["content"][:400] for item in history if item["role"] == "user"]
            if recent_user_questions:
                queries.append("\n".join([question[:500], *reversed(recent_user_questions[-2:])]))

        query_embeddings = embedding_model.encode(
            queries,
            normalize_embeddings=True,
            convert_to_numpy=True
        )

        query_embeddings = np.ascontiguousarray(
            query_embeddings, dtype=np.float32
        )

        selector = faiss.IDSelectorBatch(np.asarray(rows, dtype=np.int64))
        params = faiss.SearchParameters(sel=selector)
        scores, indices = vector_index.search(query_embeddings, min(TOP_K, len(rows)), params=params)

        results = []

        relevance = {}
        for query_number, hits in enumerate(indices):
            for score, index in zip(scores[query_number], hits):
                if index >= 0:
                    # Favor the exact question when previous topics are unrelated.
                    relevance[index] = max(relevance.get(index, -2), score - 0.08 * query_number)
        for index in sorted(relevance, key=relevance.get, reverse=True)[:TOP_K]:
            document_id, text = indexed_chunks[index]
            results.append({"document_id": document_id, "filename": documents[document_id]["filename"], "text": text})

        return results
