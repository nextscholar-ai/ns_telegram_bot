import os
import time
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(title="Local Agent Bridge")


class ChatRequest(BaseModel):
    session_id: str = Field(..., min_length=1)
    user_id: int
    message: str = Field(..., min_length=1)
    attachment_path: str | None = None


class ChatResponse(BaseModel):
    reply: str
    elapsed_ms: int


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest) -> ChatResponse:
    start = time.perf_counter()
    try:
        # Replace this stub with your actual agent call (Ollama, LangGraph, MCP client, etc.)
        reply = await run_local_agent(
            session_id=req.session_id,
            user_id=req.user_id,
            message=req.message,
            attachment_path=req.attachment_path,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    elapsed_ms = int((time.perf_counter() - start) * 1000)
    return ChatResponse(reply=reply, elapsed_ms=elapsed_ms)


async def run_local_agent(
    session_id: str,
    user_id: int,
    message: str,
    attachment_path: str | None = None,
) -> str:
    # Wire your agent runner here; keep tool execution gated/sandboxed.
    attachment = f" attachment={attachment_path}" if attachment_path else ""
    return f"[{session_id}] Received from {user_id}: {message}{attachment}"
