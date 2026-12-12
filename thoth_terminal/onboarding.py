"""Choose a first-run step without writing preferences or queueing jobs."""
from typing import Literal

from sqlalchemy.orm import Session

from thoth_terminal.models import Document, Note, Source, Thesis


def first_run_step(db: Session) -> Literal["welcome", "waiting"] | None:
    # Existence probes stop after one row even on a long-lived installation.
    if any(db.query(model.id).first() for model in (Document, Note, Thesis)):
        return None
    external = db.query(Source.id).filter(
        Source.name.notin_(("internal", "local_deep_research_library"))
    ).first()
    return "waiting" if external else "welcome"
