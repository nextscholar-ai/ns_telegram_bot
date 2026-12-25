import os
import time
import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

load_dotenv()

app = FastAPI(title="Local Agent Bridge")

GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = "openai/gpt-oss-20b"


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
    api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not api_key:
        return "GROQ_API_KEY is not set."

    attachment = f"\n[Attached file: {attachment_path}]" if attachment_path else ""
    user_content = f"{message}{attachment}"

    payload = {
        "model": GROQ_MODEL,
        "messages": [
            {"role": "user", "content": user_content},
        ],
        "temperature": 0.7,
    }

    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.post(
            GROQ_API_URL,
            json=payload,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
        )
        resp.raise_for_status()
        data = resp.json()

    return data["choices"][0]["message"]["content"].strip()
