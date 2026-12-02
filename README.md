# MindBridge AI v1.4

MindBridge AI is a programming assistant built with Vue 3, FastAPI, and Groq. It
streams answers over WebSocket and uses a local embedding model and FAISS to
retrieve relevant excerpts from uploaded documents.

MindBridge AI is the browser-facing name of DevAssist. The existing API, saved-chat
keys, and SRS-required refusal text retain their original identifiers.

## Run locally on Windows

Use the existing `backend\venv` and `backend\.env`. The backend reads
`GROQ_API_KEY` and uses `openai/gpt-oss-20b` by default; `GROQ_MODEL` can override
the default. Keep the key in `backend\.env`.

In one PowerShell window:

```powershell
cd C:\path\to\DevAssist\backend
.\venv\Scripts\python.exe -m uvicorn main:app --reload --port 8085
```

If the existing environment needs its dependencies restored:

```powershell
.\venv\Scripts\python.exe -m pip install "fastapi>=0.115" "uvicorn[standard]" "groq>=1.7,<2" python-dotenv "sentence-transformers>=6.3,<7" faiss-cpu pypdf python-multipart
```

In a separate PowerShell window, with Node.js 22.18+ in the 22.x line or
24.12+:

```powershell
cd C:\path\to\DevAssist\frontend
npm.cmd ci
npm.cmd run dev
```

For a temporary Cloudflare Quick Tunnel, set `CLOUDFLARE_HOST` to its hostname
before starting the frontend and add its `https://` origin to
`DEVASSIST_ALLOWED_ORIGINS` before starting the backend. Quick Tunnel URLs
change when recreated; keep both app servers and the tunnel running while
sharing the preview. The frontend proxies API and WebSocket requests to
`DEVASSIST_BACKEND_URL`, which defaults to `http://127.0.0.1:8085`; set it if
the backend uses another port.

### Nginx reverse proxy

Build the frontend with `npm.cmd run build`, then serve the contents of
`frontend\dist` from `/usr/share/nginx/html` and install
`nginx/default.conf` as the Nginx site configuration. The config serves the
single-page app, proxies API requests and WebSockets to FastAPI on
`127.0.0.1:8085`, and forwards the HTTPS scheme from an upstream proxy when
provided. For public access, terminate TLS at Nginx or an upstream proxy.

Open the [cover page](http://localhost:7498), [workspace](http://localhost:7498/workspace),
or [Swagger UI](http://127.0.0.1:8085/docs). Sign in at `/login`, create an
account at `/register`, or choose **Continue as guest** on the cover page.
Run `npm.cmd run build` from `frontend` to compile the production bundle. A
production host must serve the Vue entry page for `/`, `/login`, `/register`,
and `/workspace`, proxy `/auth`, `/upload`, `/documents`, `/models`, `/health`,
and `/ws` to FastAPI on the same origin, and support WebSocket upgrades for
`/ws`. Serve over HTTPS outside trusted localhost development.
Set `DEVASSIST_ALLOWED_ORIGINS` to a comma-separated list of permitted frontend
origins if you serve the UI at an address other than `http://localhost:7498` or
`http://127.0.0.1:7498`. The app is intended for trusted local use.

### Accounts and guest access

- Local accounts and hashed sessions are stored in `backend/data/accounts.sqlite3`.
  Set `MINDBRIDGE_ACCOUNTS_PATH` to use a different database. Passwords are
  hashed with scrypt, and the session cookie is HTTP-only. Local accounts do
  not require an email delivery or payment service.
- The guest workspace still reads the original `devassist_chats_v1` browser
  history and guest uploads. Signed-in chat history is stored separately per
  account in the current browser. It does not sync across browsers or devices.
- Signed-in document uploads, lists, deletes, and RAG retrieval are private to
  that account. Guests see the guest library shared by visitors to the same
  backend process. The persistence setting below applies to both libraries.

## Use MindBridge AI

- Search the sidebar by conversation title, question, or answer. Open a chat
  and use **Export** to download it as Markdown, JSON, or plain text.
- Drop files anywhere in the app or choose **Upload Document**. You can select
  multiple PDFs, UTF-8 text files, or Markdown files, each under 5 MiB. PDF
  uploads require extractable text. The first upload may download the local
  embedding model if it is not cached.
- The document sidebar reads from the backend. Delete a specific upload by
  its row, or clear the library using its header's trash button. Identical
  filenames are allowed and are tracked by distinct IDs.
- Conversations stay in the browser. Editing a message creates a branch and
  keeps the original conversation.
  Regenerating keeps previous answers; the arrow buttons switch versions.
  An interrupted response retains the partial text saved during streaming.
- Use **AI settings** to choose a text model verified against the Groq API,
  adjust response length or supported temperature, set the number of memory
  turns, and switch RAG on or off. When available, answers show retrieved
  excerpts and token usage. AI settings and theme preferences are stored in
  the current browser.
- Code fences support copying, full-screen display, and file downloads.
  Markdown supports KaTeX math. Use **Render diagram** on a Mermaid fence
  to preview it as an image; diagram configuration directives are disabled.
- Embeddings are generated locally. Relevant excerpts and recent chat turns
  are sent to Groq to generate a response.

### Optional document persistence

By default, documents are stored in memory. Browser refreshes retain them,
and backend restarts clear them. To
retain uploaded documents across restarts, add this setting to your existing
`backend\.env` or set it in the backend PowerShell environment before startup:

```dotenv
DEVASSIST_INDEX_PATH=data/documents.sqlite3
```

The path is relative to `backend` unless you provide an absolute path. The
backend creates the directory when saving the library. FAISS vectors, document
IDs, and extracted text are saved together in a local SQLite transaction. Keep
the database in a trusted location with appropriate access permissions. Use one
backend worker per database. Re-upload any documents previously held only in
memory after switching on persistence.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/` | Backend status |
| GET | `/health` | Application health and version |
| GET | `/auth/session` | Current account or guest state |
| POST | `/auth/register`, `/auth/login`, `/auth/logout` | Create, sign in to, or sign out of a local account |
| POST | `/upload` | Multipart upload with a `file` field; returns `document_id`, `filename`, and `chunks_processed` |
| GET | `/documents` | List documents with document and chunk counts |
| DELETE | `/documents/{document_id}` | Remove one upload and return the remaining library |
| DELETE | `/documents?confirm=true` | Clear the library and return empty counts |
| GET | `/models` | Verified Groq text models and their editable settings |
| WebSocket | `/ws/chat` | Send `{ "message": "...", "history": [] }` and receive `streaming`, `done`, or `error` frames |

For optional response information, send `options` with `metadata: true`.
This opts into additional `metadata` frames. Other supported options are
`model`, `response_length` (`short`, `standard`, or `long`), `temperature`
(`0` to `1` on supported models), `memory_turns` (`0` to `8`), and `rag`
(`true` or `false`).

Run account and API regressions from `backend` with
`.\venv\Scripts\python.exe -m unittest -v account_regression_tests regression_tests`.

## Regression audit

See the [architecture guide](ARCHITECTURE.md) for system boundaries and data flows.
The [feature tracker](FEATURE_TRACKER.md), [original SRS comparison](SRS_COMPLIANCE.md),
and [regression checklist](REGRESSION_CHECKLIST.md) cover audit results and commands.
