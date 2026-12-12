"""Fresh defaults and repeated initialization preserve the user's workspace."""
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from thoth_terminal.db import utcnow
from thoth_terminal.models import (
    Base, Company, Document, Note, ResearchReport, ResearchUniverse,
    Source, SourceActor, SourceState, SupplyChain, Thesis,
)
from thoth_terminal.seed import seed_all


def test_initialization_is_bare_and_preserves_existing_research():
    engine = create_engine("sqlite://")
    try:
        Base.metadata.create_all(engine)
        seed_all(engine)
        with Session(engine) as session:
            for model in (Company, Document, Note, ResearchReport, ResearchUniverse, SourceActor, SupplyChain, Thesis):
                assert session.query(model).count() == 0, model.__name__
            assert {source.name for source in session.query(Source)} == {"internal", "local_deep_research_library"}
            assert all(state.updated_at is not None for state in session.query(SourceState))
            source = session.query(Source).filter_by(name="internal").one()
            source.config = {"user_setting": "keep"}
            source.priority = 42
            session.add(Company(slug="synthetic-user-company", name="Synthetic user company", created_at=utcnow()))
            session.commit()
        seed_all(engine)
        with Session(engine) as session:
            assert session.query(Company).one().slug == "synthetic-user-company"
            source = session.query(Source).filter_by(name="internal").one()
            assert source.config == {"user_setting": "keep"}
            assert source.priority == 42
            assert session.query(Source).count() == 2
            assert session.query(SourceState).count() == 2
    finally:
        engine.dispose()


def test_first_run_is_read_only_and_advances_after_explicit_setup():
    from thoth_terminal.onboarding import first_run_step
    from thoth_terminal.source_starter_packs import install_starter_pack, starter_pack_payloads

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    seed_all(engine)
    with Session(engine) as db:
        assert first_run_step(db) == "welcome"
        assert not db.new and not db.dirty
        pack = starter_pack_payloads()[0]["id"]
        installed, count = install_starter_pack(db, pack_id=pack)
        assert count == len(installed) > 0
        db.commit()
    with Session(engine) as db:
        assert first_run_step(db) == "waiting"
        assert install_starter_pack(db, pack_id=pack)[1] == 0
        db.add(Note(title="First observation", body_md="Review this source", created_at=utcnow(), updated_at=utcnow()))
        db.flush()
        assert first_run_step(db) is None
    engine.dispose()
