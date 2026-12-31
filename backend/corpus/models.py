"""Provenance metadata schemas for separated synthetic, public research, and private clinical corpora."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class CorpusTier(StrEnum):
    """Strict logical separation between evaluation and demonstration corpora."""

    SYNTHETIC = "synthetic"
    PUBLIC_RESEARCH = "public_research"
    PRIVATE_CLINICAL = "private_clinical"


class CorpusSourcePolicy(BaseModel):
    """Verified licensing, privacy, and redistribution policy for a corpus source."""

    source_id: str
    dataset_name: str
    owner: str
    official_url: str
    api_url: str | None = None
    license: str
    commercial_or_portfolio_use_allowed: bool
    redistribution_allowed: bool
    contains_patient_level_records: bool
    deidentification_status: str
    credentials_required: bool
    automated_download_permitted: bool
    permission_status: str  # approved | manual_review_required | restricted_not_authorized
    corpus_tier: CorpusTier
    allow_external_llm: bool
    notes: str = ""


class CorpusSection(BaseModel):
    """A structured section or page extracted from a provenance-tracked document."""

    section_id: str
    heading: str
    page_number: int = 1
    text: str


class CorpusDocument(BaseModel):
    """A single document with full provenance metadata and licensing flags."""

    doc_id: str
    dataset_name: str
    source_url: str
    license: str
    retrieval_date: str = Field(default_factory=lambda: datetime.now(UTC).date().isoformat())
    checksum_sha256: str
    publication_date: str | None = None
    category: str = "clinical_research"
    deid_status: str = "published_deidentified"
    permission_status: str = "verified_open_access"
    corpus_tier: CorpusTier = CorpusTier.PUBLIC_RESEARCH
    allow_external_llm: bool = False
    title: str
    abstract: str = ""
    authors: list[str] = Field(default_factory=list)
    journal: str | None = None
    doi: str | None = None
    pmcid: str | None = None
    pmid: str | None = None
    keywords: list[str] = Field(default_factory=list)
    sections: list[CorpusSection] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

    def full_text(self) -> str:
        """Returns concatenated document text preserving headings."""
        parts: list[str] = []
        if self.title:
            parts.append(self.title)
        if self.abstract:
            parts.append(f"Abstract\n{self.abstract}")
        for sec in self.sections:
            if sec.heading:
                parts.append(f"{sec.heading}\n{sec.text}")
            else:
                parts.append(sec.text)
        return "\n\n".join(p for p in parts if p.strip())


class CorpusManifest(BaseModel):
    """Versioned snapshot of a corpus with content hash and provenance summary."""

    manifest_version: str = "1.0.0"
    dataset_name: str
    corpus_tier: CorpusTier
    created_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    corpus_hash_sha256: str
    source_policy_id: str
    document_count: int
    documents: list[CorpusDocument] = Field(default_factory=list)
    rejected_candidates: list[dict[str, str]] = Field(default_factory=list)
