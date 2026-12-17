"""Unit test for demonstration data seeder idempotency and integrity."""

import pytest
from sqlalchemy.orm import Session

from backend.models.document import Document
from backend.models.patient import Patient
from backend.models.research import ResearchStudy
from backend.models.timeline import ClinicalEvent
from backend.models.user import User
from scripts.seed_demo_data import seed_demo_data


def test_seed_demo_data_idempotent(db: Session) -> None:
    """Tests that seed_demo_data populates patients, documents, events, and studies idempotently."""
    # Run seeder with existing test session
    seed_demo_data(override_session=db)

    # Validate personas
    users = db.query(User).all()
    assert len(users) >= 4
    emails = [u.email for u in users]
    assert "admin@patient360.org" in emails
    assert "reviewer@patient360.org" in emails
    assert "researcher@patient360.org" in emails

    # Validate synthetic cohort
    patients = db.query(Patient).all()
    assert len(patients) >= 4
    mrns = [p.mrn_synthetic for p in patients]
    assert "SYNTH-10001" in mrns
    assert "SYNTH-10002" in mrns
    assert "SYNTH-10003" in mrns
    assert "SYNTH-10004" in mrns

    # Validate documents
    docs = db.query(Document).all()
    assert len(docs) >= 7

    # Validate clinical events with contradictions
    events = db.query(ClinicalEvent).all()
    assert len(events) >= 7
    contradictions = [e for e in events if e.contradiction_flag]
    assert len(contradictions) >= 4  # Eleanor echo pair + Arthur allergy pair

    # Validate research studies
    studies = db.query(ResearchStudy).all()
    assert len(studies) >= 3
    pmids = [s.pmid for s in studies]
    assert "29151359" in pmids  # FLAURA
    assert "32865377" in pmids  # EMPEROR-Reduced
    assert "32970396" in pmids  # DAPA-CKD

    # Second run to verify idempotency (no duplicate key errors or crashes)
    seed_demo_data(override_session=db)
    assert len(db.query(Patient).all()) == len(patients)
    assert len(db.query(Document).all()) == len(docs)
    assert len(db.query(ClinicalEvent).all()) == len(events)
    assert len(db.query(ResearchStudy).all()) == len(studies)


def test_seed_demo_data_dry_run_performs_zero_writes() -> None:
    """Dry-run mode previews pending counts on an empty DB without mutating tables."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from backend.core.config import settings
    from backend.core.database import Base
    from scripts.seed_demo_data import _sanitized_db_target

    mem_engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=mem_engine)
    MemSession = sessionmaker(bind=mem_engine)
    with MemSession() as mem_db:
        summary = seed_demo_data(override_session=mem_db, dry_run=True)
        assert summary["dry_run"] is True
        assert summary["patients_created"] == 4
        assert summary["documents_created"] == 10
        assert summary["studies_created"] == 3
        assert mem_db.query(Patient).count() == 0
        assert mem_db.query(Document).count() == 0
        assert mem_db.query(User).count() == 0
    mem_engine.dispose()

    label, is_local = _sanitized_db_target(
        "postgresql+psycopg2://user:SuperSecretPass@ep-falling-meadow.neon.tech/neondb?sslmode=require"
    )
    assert is_local is False
    assert "SuperSecretPass" not in label
    assert "ep-falling-meadow.neon.tech" in label

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(
            settings,
            "DATABASE_URL",
            "postgresql+psycopg2://user:SuperSecretPass@ep-falling-meadow.neon.tech/neondb?sslmode=require",
        )
        mp.setattr(settings, "ENVIRONMENT", "development")
        with pytest.raises(RuntimeError, match="Refusing to seed remote database target"):
            seed_demo_data()


def test_seed_demo_data_resyncs_vectors_for_existing_docs_and_skips_research_chunks() -> None:
    """Re-running seeder indexes existing patient documents into Weaviate and never passes patient_id=None chunks."""
    from unittest.mock import MagicMock, patch

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from backend.core.config import settings
    from backend.core.database import Base

    mem_engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=mem_engine)
    MemSession = sessionmaker(bind=mem_engine)
    with MemSession() as mem_db:
        # First run without Weaviate (seed SQL only)
        seed_demo_data(override_session=mem_db, skip_vectors=True)
        assert mem_db.query(Document).count() == 10

        mock_store = MagicMock()
        mock_store.collection_name = settings.WEAVIATE_COLLECTION_NAME
        mock_store.upsert_chunks.side_effect = lambda chunks: len(chunks)

        with patch("scripts.seed_demo_data.get_weaviate_vector_store", return_value=mock_store):
            summary = seed_demo_data(override_session=mem_db)

        assert summary["documents_created"] == 0
        assert summary["vectors_indexed"] == 7
        assert mock_store.upsert_chunks.call_count == 7
        for call in mock_store.upsert_chunks.call_args_list:
            for chunk in call.args[0]:
                assert chunk.metadata_json.get("patient_id") is not None
    mem_engine.dispose()
