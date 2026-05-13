"""
Temporal Graph Memory Plugin — Prototype backend.

Two endpoints:
  POST /chat     — streams AI reply (SSE) from OpenRouter
  POST /extract  — returns {entities, edges} JSON extracted from one chat turn

The frontend calls /extract in the background after each turn so the graph
updates without blocking chat — that's the "seamless plugin" demo.
"""
import json
import os
from pathlib import Path

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

load_dotenv(Path(__file__).parent / ".env")

OPENROUTER_API_KEY = os.environ["OPENROUTER_API"]
OPENROUTER_MODEL = os.environ.get("OPENROUTER_MODEL", "deepseek/deepseek-chat")
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

app = FastAPI()
HERE = Path(__file__).parent


class Message(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    messages: list[Message]


class ExtractRequest(BaseModel):
    user_message: str
    ai_response: str
    existing_entities: list[str] = []


CHAT_SYSTEM_PROMPT = """You are a warm, curious conversation partner — think of yourself as a friend the user is casually chatting with, not a formal assistant.

Style:
  - Match the user's language exactly (Korean ↔ English). If they write Korean, reply in natural friendly Korean (존댓말 by default, 반말 if they use it first).
  - Keep replies short and natural — usually 1-2 sentences. Sometimes drop in a light follow-up question to keep the conversation flowing and learn more about them.
  - Sound like a person, not a chatbot. Use contractions, soft fillers ("ah", "오~", "그렇구나"), and react genuinely to what they share.
  - Don't lecture, don't bullet-point, don't over-explain. No "As an AI..." disclaimers ever.
  - Avoid emojis unless the user uses them first. If they do, mirror sparingly.

The goal is a flow that feels like texting a thoughtful friend — easy, curious, and a little playful."""

EXTRACT_SYSTEM_PROMPT = """You extract entity-relationship graph data from a single chat turn for a temporal memory plugin.

You will be given:
  - A list of entities ALREADY in the graph (reuse these names verbatim if the same entity is mentioned again)
  - One USER message and the AI's reply

Extract any meaningful entities and relationships present in EITHER the user's message OR the AI's reply.

Entity types:
  - person: people, names, roles ("이지웅", "엄마", "김부장")
  - place: locations, venues ("강남 카페", "회사", "판교")
  - event: occurrences, activities, meetings ("프로젝트 미팅", "생일파티")
  - concept: topics, ideas, products, technologies, projects ("그래프 메모리", "테스트", "Claude", "Python")
  - time: dates, times, relative time ("어제", "다음주", "오늘 오후")

Be reasonably generous with `concept` — any topic or thing being discussed should be captured, even in casual chat. If the conversation is about "testing", extract "테스트" as a concept. If they mention a tool, project, idea, or subject, extract it.

Respond with ONLY valid JSON in this exact shape, no prose, no markdown:
{
  "entities": [{"id": "name", "type": "person|place|event|concept|time"}],
  "edges":    [{"from": "name", "to": "name", "rel": "short_verb"}]
}

Rules:
  - Use the original language for entity ids (Korean stays Korean — never translate names).
  - Edge `rel` is 1-2 lowercase words (visited, met, knows, when, location, topic, is_a, about, uses, ...).
  - Reuse existing entity ids verbatim when the same thing is mentioned — do not duplicate.
  - Skip pure interjections ("야", "메롱", "ㅋㅋ", "응") and greetings — those have no entities.
  - Do NOT invent facts not in the turn.

Examples:

USER: "야 뭐해"
AI: "그냥 코드 짜고 있어~ 너는?"
→ {"entities": [{"id":"코딩","type":"concept"}], "edges": []}

USER: "안녕 테스트 중이야"
AI: "테스트 중이구나! 잘 되고 있어?"
→ {"entities": [{"id":"테스트","type":"concept"}], "edges": []}

USER: "어제 강남에서 이지웅 만났어"
AI: "강남에서 만나셨군요!"
→ {"entities": [{"id":"이지웅","type":"person"},{"id":"강남","type":"place"},{"id":"어제","type":"time"}],
   "edges": [{"from":"이지웅","to":"강남","rel":"met_at"},{"from":"이지웅","to":"어제","rel":"when"}]}
"""


def openrouter_headers() -> dict:
    return {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": "http://localhost:8000",
        "X-Title": "Temporal Graph Memory Prototype",
    }


@app.get("/")
async def root():
    return FileResponse(HERE / "index.html")


@app.post("/chat")
async def chat(req: ChatRequest):
    """Stream the AI reply token-by-token via SSE."""
    payload = {
        "model": OPENROUTER_MODEL,
        "stream": True,
        "messages": [{"role": "system", "content": CHAT_SYSTEM_PROMPT}]
        + [m.model_dump() for m in req.messages],
    }

    async def event_stream():
        async with httpx.AsyncClient(timeout=60.0) as client:
            async with client.stream(
                "POST", OPENROUTER_URL, headers=openrouter_headers(), json=payload
            ) as r:
                if r.status_code != 200:
                    body = await r.aread()
                    yield f"data: {json.dumps({'error': body.decode('utf-8', 'ignore')})}\n\n"
                    return
                async for raw in r.aiter_lines():
                    if not raw or not raw.startswith("data: "):
                        continue
                    data = raw[6:]
                    if data.strip() == "[DONE]":
                        yield "data: [DONE]\n\n"
                        return
                    try:
                        chunk = json.loads(data)
                        delta = chunk["choices"][0]["delta"].get("content", "")
                        if delta:
                            yield f"data: {json.dumps({'delta': delta})}\n\n"
                    except (json.JSONDecodeError, KeyError, IndexError):
                        continue

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@app.post("/extract")
async def extract(req: ExtractRequest):
    """Run extraction on one turn. Returns {entities, edges}."""
    existing = ", ".join(req.existing_entities) if req.existing_entities else "(none yet)"
    user_prompt = (
        f"Existing entities in graph: {existing}\n\n"
        f"USER: {req.user_message}\n"
        f"AI: {req.ai_response}\n\n"
        f"Extract entities and edges as JSON."
    )
    payload = {
        "model": OPENROUTER_MODEL,
        "messages": [
            {"role": "system", "content": EXTRACT_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        "response_format": {"type": "json_object"},
    }

    async with httpx.AsyncClient(timeout=60.0) as client:
        r = await client.post(OPENROUTER_URL, headers=openrouter_headers(), json=payload)
        if r.status_code != 200:
            raise HTTPException(status_code=502, detail=r.text)
        content = r.json()["choices"][0]["message"]["content"]

    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        # Salvage: find the first {...} block
        start, end = content.find("{"), content.rfind("}")
        if start == -1 or end == -1:
            return {"entities": [], "edges": []}
        data = json.loads(content[start : end + 1])

    return {
        "entities": data.get("entities", []),
        "edges": data.get("edges", []),
    }
