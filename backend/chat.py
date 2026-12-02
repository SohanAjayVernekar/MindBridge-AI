import asyncio
import json
import logging
from contextlib import aclosing
from time import monotonic
from typing import Literal

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from groq import APITimeoutError, RateLimitError
from pydantic import BaseModel, Field, StrictBool, ValidationError

from accounts import current_account
from config import ALLOWED_ORIGINS, MODEL
from llm import budget_references, generate_response, get_models
from rag import retrieve_context

router = APIRouter()
logger = logging.getLogger("uvicorn.error")
generation_slots = asyncio.Semaphore(4)

MAX_HISTORY_CHARACTERS = 2000
MAX_MESSAGE_CHARACTERS = 12000
MAX_FRAME_CHARACTERS = 100000


class ChatOptions(BaseModel):
    model: str | None = Field(default=None, max_length=100)
    response_length: Literal["short", "standard", "long"] = "standard"
    temperature: float | None = Field(default=None, ge=0, le=1, strict=True)
    memory_turns: int = Field(default=3, ge=0, le=8, strict=True)
    rag: StrictBool = True
    metadata: StrictBool = False


def validate_history(history, turns):
    if not isinstance(history, list) or not turns:
        return []

    validated = []
    current_user = None
    for item in history[-32:]:
        if not isinstance(item, dict):
            current_user = None
            continue
        content = item.get("content")
        if not isinstance(content, str) or not content.strip():
            current_user = None
            continue
        role = item.get("role")
        if role == "user":
            current_user = content[:MAX_HISTORY_CHARACTERS]
            continue
        if role == "assistant" and current_user:
            validated.extend((
                {"role": "user", "content": current_user},
                {"role": "assistant", "content": content[:MAX_HISTORY_CHARACTERS]},
            ))
        current_user = None
    return validated[-2 * turns:]


@router.get("/models")
async def list_models():
    try:
        return await get_models()
    except Exception as error:
        logger.warning("event=model_list_failed error_type=%s", type(error).__name__)
        raise HTTPException(status_code=503, detail="Unable to verify Groq model availability.") from None


async def send_error(websocket, message):
    await websocket.send_json({"status": "error", "message": message})


async def stream_answer(websocket, data):
    if not isinstance(data, dict):
        return await send_error(websocket, "Invalid request.")
    message = data.get("message")
    if not isinstance(message, str) or not message.strip():
        return await send_error(websocket, "Please enter a valid question.")
    if len(message) > MAX_MESSAGE_CHARACTERS:
        return await send_error(websocket, "The question must be 12,000 characters or fewer.")
    try:
        options = ChatOptions.model_validate(data.get("options", {}))
    except ValidationError:
        return await send_error(websocket, "Invalid chat settings.")
    history = validate_history(data.get("history"), options.memory_turns)
    model = options.model or MODEL
    started = monotonic()
    try:
        async with asyncio.timeout(90), generation_slots:
            account = await run_in_threadpool(current_account, websocket)
            owner = account["id"] if account else None
            expected = data.get("workspace_id")
            if expected is not None and expected != (owner or "guest"):
                return await send_error(websocket, "Your session changed. Reopen the workspace to continue.")
            if options.model:
                available = await get_models()
                if model not in {item["id"] for item in available["models"]}:
                    return await send_error(websocket, "The selected model is not available.")
            context = (
                await run_in_threadpool(retrieve_context, message, history, owner)
                if options.rag else []
            )
            context = budget_references(context)
            if options.metadata:
                await websocket.send_json({"status": "metadata", "sources": context, "model": model})
            stream = generate_response(
                message, context, history, model=model, response_length=options.response_length,
                temperature=options.temperature, include_usage=options.metadata,
            )
            async with aclosing(stream):
                async for frame in stream:
                    await websocket.send_json(frame)
            await websocket.send_json({"status": "done"})
            logger.info("event=chat_completed model=%s duration_ms=%d", model, (monotonic() - started) * 1000)
    except RateLimitError as error:
        delay = error.response.headers.get("retry-after", "")
        # Preserve the SRS message for original WebSocket clients. Updated
        # clients opt in to provider-specific retry timing with metadata.
        seconds = 10
        if options.metadata and delay.isascii() and delay.isdecimal() and len(delay) <= 6:
            seconds = max(1, int(delay))
        await send_error(websocket, f"Traffic is high. Please wait {seconds} seconds before asking again.")
    except (TimeoutError, APITimeoutError):
        await send_error(websocket, "The response timed out. Please retry.")
    except WebSocketDisconnect:
        raise
    except Exception as error:
        logger.warning("event=chat_failed error_type=%s", type(error).__name__)
        await send_error(websocket, "Unable to generate response.")


async def read_requests(websocket, requests):
    while True:
        frame = await websocket.receive()
        if frame["type"] == "websocket.disconnect":
            raise WebSocketDisconnect(frame.get("code", 1000))
        data = None
        text = frame.get("text")
        if text is not None and len(text) <= MAX_FRAME_CHARACTERS:
            try:
                data = json.loads(text)
            except (ValueError, RecursionError):
                pass
        try:
            requests.put_nowait(data)
        except asyncio.QueueFull:
            await websocket.close(code=1008, reason="Too many queued messages.")
            raise WebSocketDisconnect(1008) from None


@router.websocket("/ws/chat")
async def chat(websocket: WebSocket):
    origin = websocket.headers.get("origin")
    if origin and origin not in ALLOWED_ORIGINS:
        await websocket.close(code=1008)
        return

    await websocket.accept()
    requests = asyncio.Queue(maxsize=4)
    try:
        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(read_requests(websocket, requests))
            while True:
                await stream_answer(websocket, await requests.get())
    except* WebSocketDisconnect:
        logger.debug("event=chat_disconnected")
