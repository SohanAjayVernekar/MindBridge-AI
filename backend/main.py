import logging
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool

from accounts import router as accounts_router, workspace_owner
from chat import router as chat_router
from rag import add_document, clear_documents, delete_document, list_documents

app = FastAPI(title="DevAssist Chatbot", version="1.4.0")
app.include_router(chat_router)
app.include_router(accounts_router)
logger = logging.getLogger("uvicorn.error")

MAX_FILE_SIZE = 5 * 1024 * 1024
ALLOWED_EXTENSIONS = {".pdf", ".txt", ".md"}


@app.get("/")
async def home():
    return {"message": "Welcome to DevAssist Chatbot", "status": "Backend is running"}


@app.get("/health")
def health():
    return {"status": "ok", "version": app.version}


@app.get("/documents")
def get_documents(owner: str | None = Depends(workspace_owner)):
    return list_documents(owner)


@app.delete("/documents/{document_id}")
def remove_document(document_id: str, owner: str | None = Depends(workspace_owner)):
    try:
        snapshot = delete_document(document_id, owner)
    except Exception:
        logger.exception("event=document_delete_failed")
        raise HTTPException(status_code=500, detail="Unable to delete the document.")
    if snapshot is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    logger.info("event=document_deleted document_id=%s", document_id)
    return snapshot


@app.delete("/documents")
def remove_all_documents(confirm: bool = False, owner: str | None = Depends(workspace_owner)):
    if not confirm:
        raise HTTPException(status_code=400, detail="Set confirm=true to clear all documents.")
    try:
        return clear_documents(owner)
    except Exception:
        logger.exception("event=document_clear_failed")
        raise HTTPException(status_code=500, detail="Unable to clear the document library.")


@app.post("/upload")
async def upload_document(file: UploadFile = File(...), owner: str | None = Depends(workspace_owner)):
    try:
        filename = file.filename or ""
        if len(filename) > 255:
            raise HTTPException(status_code=400, detail="The filename must be 255 characters or fewer.")
        if Path(filename).suffix.lower() not in ALLOWED_EXTENSIONS:
            raise HTTPException(status_code=400, detail="Only PDF, TXT and MD files are allowed.")

        content = await file.read(MAX_FILE_SIZE)
        if len(content) >= MAX_FILE_SIZE:
            raise HTTPException(status_code=413, detail="File must be smaller than 5 MB.")

        document = await run_in_threadpool(add_document, filename, content, owner)
        logger.info("event=document_uploaded document_id=%s chunks=%d", document["id"], document["chunks"])
        return {
            "status": "success",
            "chunks_processed": document["chunks"],
            "filename": filename,
            "document_id": document["id"],
        }
    except HTTPException:
        raise
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception:
        logger.exception("event=document_upload_failed")
        raise HTTPException(status_code=500, detail="Unable to process document.")
    finally:
        await file.close()
