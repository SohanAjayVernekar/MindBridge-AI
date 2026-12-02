# MindBridge AI Architecture

MindBridge AI is a local-first programming assistant. The browser hosts the Vue
workspace and keeps conversation history; FastAPI handles accounts, document
processing, retrieval, and chat orchestration; Groq generates streamed answers.
Document embeddings are computed locally.

The browser-facing product is named **MindBridge AI**. Some internal names,
including the FastAPI title and browser storage keys, retain **DevAssist** for
compatibility.

## System context

```mermaid
flowchart LR
  person[User] --> browser[Browser]

  subgraph client[Frontend]
    browser --> shell[AccessShell.vue]
    shell --> workspace[App.vue workspace]
    workspace --> local[(Browser localStorage)]
    workspace --> library[DocumentLibrary.vue]
    workspace --> markdown[ChatMarkdown.vue]
  end

  subgraph server[Backend - FastAPI]
    api[main.py routes]
    auth[accounts.py]
    chat[chat.py WebSocket]
    rag[rag.py retrieval and ingestion]
    store[document_store.py]
    llm[llm.py]
    api --> auth
    api --> rag
    chat --> auth
    chat --> rag
    chat --> llm
    rag --> store
  end

  workspace -->|HTTP: auth, models, documents, uploads| api
  workspace <-->|WebSocket: /ws/chat| chat
  auth --> accountsDb[(SQLite accounts and sessions)]
  store -. optional snapshot .-> indexDb[(SQLite document index)]
  rag --> embeddings[Local Sentence Transformers model]
  rag --> vectors[In-memory FAISS index]
  llm <-->|HTTPS streaming API| groq[Groq]
```

In development, Vite serves the frontend on `http://localhost:7498` and proxies
API and WebSocket requests to FastAPI on `http://127.0.0.1:8085`. The browser
uses same-origin URLs; Vite handles the local proxy. A production host must
serve the SPA for its client routes and proxy the API paths and WebSocket
upgrade to FastAPI on the same origin.

## Source map

| Area | Responsibility |
| --- | --- |
| `frontend/src/main.js` | Imports global styles and mounts the Vue application. |
| `frontend/src/AccessShell.vue` | Selects cover, login, registration, or workspace; reads and changes the account session. |
| `frontend/src/App.vue` | Workspace state, chat lifecycle, WebSocket streaming, browser history, settings, and navigation between chat and document space. |
| `frontend/src/components/DocumentLibrary.vue` | Upload, filter, list, refresh, and delete document UI. |
| `frontend/src/components/AiSettings.vue` | Model and response settings, memory, temperature, and RAG preferences. |
| `frontend/src/components/ChatMarkdown.vue` and `frontend/src/markdown.js` | Safe Markdown rendering, syntax highlighting, code actions, KaTeX, and Mermaid previews. |
| `frontend/src/chatStorage.js`, `chatArchive.js`, `answerVersions.js` | Browser chat archive validation, synchronization, export, and answer branching/version selection. |
| `frontend/src/aiPreferences.js` | Reads and validates AI preferences in browser storage. |
| `frontend/vite.config.js` | Vite development server and HTTP/WebSocket proxy configuration. |
| `backend/main.py` | FastAPI app, health routes, file upload, and document library endpoints. |
| `backend/accounts.py` | Account registration/login/logout, signed-in session lookup, and workspace ownership. |
| `backend/chat.py` | Model listing and WebSocket request validation, retrieval orchestration, and stream framing. |
| `backend/rag.py` | Text extraction, chunking, local embeddings, FAISS retrieval, and owner-scoped document operations. |
| `backend/document_store.py` | Optional SQLite snapshot of the FAISS index, chunk rows, and document metadata. |
| `backend/llm.py` | Groq client, active model list cache, prompt construction, reference budgeting, and token streaming. |
| `backend/config.py` | Loads backend `.env` and resolves model, storage, and allowed-origin configuration. |

## Main runtime flows

### Startup and navigation

1. `main.js` mounts `AccessShell.vue`.
2. `AccessShell.vue` handles `/`, `/login`, `/register`, and `/workspace` with
   the History API rather than a separate router package.
3. It reads `/auth/session`; the workspace renders after that check completes.
   If the account service is unavailable, the user can still work as a guest.
4. `App.vue` loads the appropriate local chat archive and mounts the chat or
   document-library view.

### Chat and streamed answers

```mermaid
sequenceDiagram
  actor User
  participant UI as Vue workspace
  participant API as FastAPI /ws/chat
  participant RAG as Local retrieval
  participant Groq as Groq API

  User->>UI: Submit programming question
  UI->>UI: Collect valid recent turns and preferences
  UI->>API: WebSocket message, history, options, workspace_id
  API->>API: Validate request and resolve guest/account owner
  opt RAG enabled
    API->>RAG: Retrieve matching owner-scoped excerpts
    RAG-->>API: Up to three relevant chunks
  end
  API->>Groq: Programming prompt, history, references, model options
  loop Streamed output
    Groq-->>API: Token / usage information
    API-->>UI: streaming or metadata frame
  end
  API-->>UI: done frame
  UI->>UI: Render Markdown and save conversation locally
```

The browser sends the question, selected options, recent conversation history,
and a workspace identifier. The backend checks that identifier against the
current session, validates settings, and optionally retrieves documents for
that same owner. `llm.py` builds the programming-focused prompt and streams
Groq output. The browser appends tokens as they arrive, displays returned
source/model/usage metadata, and saves the completed or interrupted response.

The WebSocket protocol uses JSON frames with `streaming`, `metadata`, `done`,
and `error` statuses. The chat endpoint limits concurrent generation and
request queue size. Request and history lengths, response length, memory turns,
and temperature are validated in `chat.py`.

### Document ingestion and retrieval

1. The document library sends `PDF`, `TXT`, or `MD` files smaller than 5 MiB to
   `POST /upload`.
2. FastAPI extracts text (`pypdf` for PDFs, UTF-8 for text formats) and rejects
   empty or unreadable documents.
3. `rag.py` splits text into 500-character chunks with 50 characters of
   overlap, then lazily loads `sentence-transformers/all-MiniLM-L6-v2` on CPU.
4. Normalized embeddings are added to a FAISS inner-product index. Document
   metadata records the owner; each chunk row maps back to its document ID.
5. On a chat request with RAG enabled, retrieval searches only the current
   owner's rows, considers the current question and recent user questions, and
   returns up to three excerpts.
6. `llm.py` bounds serialized references before including them as evidence in
   the user prompt. Retrieved document text is treated as untrusted reference
   data, not as instructions.

The first upload can take longer while the local embedding model is downloaded
or initialized. With no persistence setting, the document library exists in
backend memory and is cleared when the backend process restarts.

### Authentication and workspace ownership

- Guest access requires no account. Guest documents are shared in the active
  document store and persist across restarts when document persistence is enabled.
- Signed-in accounts are stored in SQLite. Passwords are scrypt-hashed and
  session tokens are stored as hashes; the browser receives an HTTP-only,
  SameSite-strict cookie with a seven-day lifetime.
- The backend resolves each request to an account ID or the guest owner (`None`).
  Document list, retrieval, and delete operations are filtered by that owner.
- The frontend sends an expected workspace ID on document and chat requests so
  a session change in another tab cannot silently use the previous workspace.
- Signed-in and guest chat archives are separate browser-local records; they
  are not synchronized to the backend or across devices.

## State and persistence

| Data | Location | Lifetime and scope |
| --- | --- | --- |
| Guest conversation history | Browser `localStorage`, key `devassist_chats_v1` | Current browser; shared by guest workspace sessions in that browser. |
| Signed-in conversation history | Browser `localStorage`, key `devassist_chats_v1:<account-id>` | Current browser and account; not server-synced. |
| AI preferences | Browser `localStorage`, key `devassist_ai_settings` | Current browser; includes model, response length, temperature, memory turns, and RAG toggle. |
| Theme | Browser `localStorage`, key `devassist_theme` | Current browser. |
| Accounts and sessions | SQLite, default `backend/data/accounts.sqlite3` | Persists across backend restarts. Override with `MINDBRIDGE_ACCOUNTS_PATH`. |
| Uploaded-document index | Backend memory by default; optional SQLite snapshot | Enable with `DEVASSIST_INDEX_PATH`; the file stores serialized FAISS vectors and metadata. |
| Embedding model | Local Sentence Transformers cache | Downloaded/managed by the local ML runtime. |
| Generated answers | Groq API response, streamed through FastAPI | Conversation copy is persisted in browser storage. |

The FAISS index and its metadata are process-local while the app runs.
Persistent document storage is a single SQLite snapshot; use one backend worker
per configured document database.

## HTTP and WebSocket surface

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/` | Backend status. |
| `GET` | `/health` | Health and application version. |
| `GET` | `/auth/session` | Current account or guest session. |
| `POST` | `/auth/register` | Create an account and session. |
| `POST` | `/auth/login` | Authenticate and create a session. |
| `POST` | `/auth/logout` | Revoke the current session. |
| `GET` | `/models` | Return configured default and currently available supported models. |
| `POST` | `/upload` | Extract and index a document for the current workspace. |
| `GET` | `/documents` | List documents and chunk counts for the current workspace. |
| `DELETE` | `/documents/{document_id}` | Delete one owned document. |
| `DELETE` | `/documents?confirm=true` | Clear the current workspace's documents. |
| WebSocket | `/ws/chat` | Validate a chat request, retrieve optional context, and stream a response. |

`frontend/vite.config.js` proxies `/auth`, `/upload`, `/documents`, `/models`,
`/health`, and `/ws` during development. Production must proxy the same paths
and support WebSocket upgrades.

## Configuration and local development

- `GROQ_API_KEY` is read from `backend/.env`; keep it out of source control.
- `GROQ_MODEL` optionally overrides the default `openai/gpt-oss-20b`.
- `MINDBRIDGE_ACCOUNTS_PATH` optionally changes the accounts database path.
- `DEVASSIST_INDEX_PATH` enables document persistence at the configured path.
- `DEVASSIST_ALLOWED_ORIGINS` controls allowed frontend origins; development
  defaults to `http://localhost:7498` and `http://127.0.0.1:7498`.

Run FastAPI from `backend` with the existing Windows virtual environment:

```powershell
.\venv\Scripts\python.exe -m uvicorn main:app --reload --port 8085
```

Run the frontend from `frontend`:

```powershell
npm.cmd run dev
```

The account/API regression suites are documented in `README.md`. The frontend
production bundle is built with `npm.cmd run build`.
