"""Local workspace control surface for renewable research goals."""
import threading

from fastapi import APIRouter, FastAPI, HTTPException, Request

from thoth_terminal.agent.llm_client import LLM_METADATA_KEY, ChatMessage, chat_json_auto
from thoth_terminal.config import settings
from thoth_terminal.db import session_factory
from thoth_terminal.renewable_goals import Command, GoalLoop
from thoth_terminal.security import build_security_posture

router = APIRouter()


def deepseek(prompt: str, cancel: threading.Event) -> dict:
    if cancel.is_set():
        raise InterruptedError
    answer = chat_json_auto(messages=[ChatMessage(role="user", content=prompt)],
                            provider="deepseek", model=settings.deepseek_model,
                            timeout_s=90, max_output_tokens=1500)
    # The client adds usage metadata after parsing the model's JSON.
    answer.pop(LLM_METADATA_KEY, None)
    return answer


def start(app: FastAPI) -> GoalLoop | None:
    if build_security_posture(settings).public:
        return None
    loop = GoalLoop(session_factory(), deepseek, "deepseek", settings.deepseek_model)
    app.state.research_goals = loop
    loop.thread.start()
    return loop


@router.post("/api/research/goal")
def control(request: Request, body: Command) -> dict:
    if getattr(request.state, "public_surface", False) or build_security_posture(settings).public:
        raise HTTPException(404)
    origin = str(request.base_url).rstrip("/")
    if (request.headers.get("x-thoth-goal") != "1"
            or request.headers.get("sec-fetch-site") not in (None, "same-origin")
            or request.headers.get("origin", origin) != origin):
        raise HTTPException(403)
    try:
        return request.app.state.research_goals.command(body)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
