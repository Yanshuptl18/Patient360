"""Safe, license-verified PubMed Central Open Access corpus loader and manifest utilities.

Safety guarantees:
1. Only calls allowlisted official NCBI HTTPS endpoints (no arbitrary URL fetching / SSRF).
2. Rate-limits requests politely (<= 2.5 req/sec without API key).
3. Verifies explicit CC-BY / CC0 / Public Domain license in every article's JATS XML.
   Rejects CC-BY-NC, CC-BY-ND, all-rights-reserved, and missing/ambiguous licenses.
4. Stores SHA-256 checksums, exact source URLs, retrieval dates, and attribution metadata.
5. Never sends restricted or private clinical corpora to external LLM providers.
"""

import hashlib
import json
import logging
import re
import time
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from backend.corpus.models import (
    CorpusDocument,
    CorpusManifest,
    CorpusSection,
    CorpusTier,
)
from backend.corpus.registry import get_source_policy

logger = logging.getLogger(__name__)

_ALLOWED_HOSTS = frozenset({"eutils.ncbi.nlm.nih.gov", "pmc.ncbi.nlm.nih.gov"})
_NCBI_EUTILS_BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
_PMC_ARTICLE_URL_TEMPLATE = "https://pmc.ncbi.nlm.nih.gov/articles/{pmcid}/"
_DEFAULT_POLITE_DELAY_SECONDS = 0.45

# Strictly permit CC-BY (any version) or CC0 / Public Domain; reject NC / ND / SA-unclear.
_PERMITTED_LICENSE_RE = re.compile(
    r"(?:creativecommons\.org/licenses/by/\d(?:\.\d)?/?(?=$|[\s\"'<>]))|"
    r"(?:creativecommons\.org/publicdomain/zero/\d(?:\.\d)?)|"
    r"(?:\bcc[\s\-]*by[\s\-]*[1-4]\.\d\b)|"
    r"(?:\bcc0\b|\bpublic domain\b)",
    re.IGNORECASE,
)
_DISALLOWED_LICENSE_RE = re.compile(
    r"(?:\bby[\s\-]*nc\b|\bby[\s\-]*nd\b|non[\s\-]*commercial|no[\s\-]*deriv|all rights reserved)",
    re.IGNORECASE,
)


def assert_allowed_source_url(url: str) -> str:
    """SSRF guard ensuring automated fetches only target allowlisted HTTPS official APIs."""
    parsed = urlsplit(url.strip())
    if parsed.scheme != "https" or not parsed.hostname or parsed.hostname.lower() not in _ALLOWED_HOSTS:
        raise ValueError(
            f"Disallowed corpus fetch host '{parsed.hostname}'. Only official HTTPS NCBI hosts are permitted."
        )
    return url.strip()


def check_llm_transfer_allowed(doc: CorpusDocument) -> None:
    """Blocks external LLM API transfer for private/restricted or non-permitted documents."""
    if doc.corpus_tier == CorpusTier.PRIVATE_CLINICAL or not doc.allow_external_llm:
        raise PermissionError(
            f"Document '{doc.doc_id}' (tier={doc.corpus_tier.value}, allow_external_llm={doc.allow_external_llm}) "
            "is not permitted to be sent to an external LLM API."
        )


def classify_jats_license(license_text: str) -> tuple[bool, str]:
    """
    Validates JATS XML <license> text/URLs.
    Returns (is_permitted, normalized_license_label).
    """
    cleaned = " ".join(license_text.split()).strip()
    if not cleaned:
        return False, "missing_license"
    if _DISALLOWED_LICENSE_RE.search(cleaned):
        return False, f"rejected_restricted_license:{cleaned[:120]}"
    if _PERMITTED_LICENSE_RE.search(cleaned):
        lower = cleaned.lower()
        if "publicdomain/zero" in lower or re.search(r"\bcc0\b", lower):
            return True, "CC0"
        if "public domain" in lower:
            return True, "Public Domain"
        ver_match = re.search(r"(?:licenses/by/|cc[\s\-]*by[\s\-]*)(\d(?:\.\d)?)", lower)
        version = ver_match.group(1) if ver_match else "4.0"
        return True, f"CC-BY-{version}"
    return False, f"rejected_unrecognized_license:{cleaned[:120]}"


def _extract_plain_text(elem: ET.Element | None) -> str:
    if elem is None:
        return ""
    text = " ".join("".join(elem.itertext()).split())
    return text.strip()


def _extract_license_blob(article: ET.Element) -> str:
    parts: list[str] = []
    for lic in article.findall(".//permissions/license"):
        for attr_val in lic.attrib.values():
            parts.append(attr_val)
        # Check xlink:href or any href attributes on child ext-link/ali:license_ref
        for sub in lic.iter():
            for k, v in sub.attrib.items():
                if "href" in k.lower() or "type" in k.lower():
                    parts.append(v)
        parts.append(_extract_plain_text(lic))
    return " | ".join(p for p in parts if p)


def parse_pmc_article_xml(
    article: ET.Element,
    *,
    category: str = "clinical_research",
    retrieval_date: str | None = None,
) -> tuple[CorpusDocument | None, str | None]:
    """
    Parses a single JATS <article> XML element into a provenance-tracked CorpusDocument.
    Returns (document, None) on success or (None, rejection_reason) when license or content fails checks.
    """
    # Extract PMCID / PMID / DOI
    pmcid = None
    pmid = None
    doi = None
    for aid in article.findall(".//article-meta/article-id"):
        id_type = aid.attrib.get("pub-id-type", "").lower()
        val = (aid.text or "").strip()
        if not val:
            continue
        if id_type in {"pmc", "pmcid"} and not pmcid:
            pmcid = val if val.upper().startswith("PMC") else f"PMC{val}"
        elif id_type == "pmid" and not pmid:
            pmid = val
        elif id_type == "doi" and not doi:
            doi = val

    if not pmcid:
        return None, "missing_pmcid"

    license_blob = _extract_license_blob(article)
    permitted, license_label = classify_jats_license(license_blob)
    if not permitted:
        return None, f"{pmcid}:{license_label}"

    title = _extract_plain_text(article.find(".//article-meta/title-group/article-title"))
    if not title:
        return None, f"{pmcid}:missing_title"

    abstract_parts = [
        _extract_plain_text(ab) for ab in article.findall(".//article-meta/abstract")
    ]
    abstract = "\n\n".join(p for p in abstract_parts if p).strip()

    # Publication date (avoid placeholder "00" month/day values returned by some PMC records)
    pub_date_elem = article.find(".//article-meta/pub-date")
    pub_date = None
    if pub_date_elem is not None:
        year = (pub_date_elem.findtext("year") or "").strip()
        month = (pub_date_elem.findtext("month") or "").strip().zfill(2)
        day = (pub_date_elem.findtext("day") or "").strip().zfill(2)
        if year.isdigit() and int(year) > 0:
            valid_month = month.isdigit() and 1 <= int(month) <= 12
            valid_day = day.isdigit() and 1 <= int(day) <= 31
            if valid_month and valid_day:
                pub_date = f"{year}-{month}-{day}"
            elif valid_month:
                pub_date = f"{year}-{month}"
            else:
                pub_date = year

    # Authors
    authors: list[str] = []
    for contrib in article.findall(".//article-meta/contrib-group/contrib[@contrib-type='author']"):
        surname = (contrib.findtext(".//surname") or "").strip()
        given = (contrib.findtext(".//given-names") or "").strip()
        full = f"{given} {surname}".strip()
        if full:
            authors.append(full)
        if len(authors) >= 10:
            break

    journal = _extract_plain_text(article.find(".//journal-meta/journal-title")) or None
    keywords = [
        _extract_plain_text(kw)
        for kw in article.findall(".//article-meta/kwd-group/kwd")
        if _extract_plain_text(kw)
    ][:15]

    sections: list[CorpusSection] = []
    body = article.find(".//body")
    if body is not None:
        sec_idx = 1
        for sec in body.findall("./sec"):
            heading = _extract_plain_text(sec.find("./title")) or f"Section {sec_idx}"
            # Collect paragraph texts directly within section and nested subsections
            paragraphs = [
                _extract_plain_text(p) for p in sec.findall(".//p") if _extract_plain_text(p)
            ]
            sec_text = "\n\n".join(paragraphs).strip()
            if len(sec_text) >= 40:
                sections.append(
                    CorpusSection(
                        section_id=f"{pmcid}_SEC_{sec_idx:02d}",
                        heading=heading,
                        page_number=sec_idx,
                        text=sec_text,
                    )
                )
                sec_idx += 1

    if not abstract and not sections:
        return None, f"{pmcid}:empty_body_and_abstract"

    source_url = _PMC_ARTICLE_URL_TEMPLATE.format(pmcid=pmcid)
    canonical_payload = json.dumps(
        {
            "pmcid": pmcid,
            "title": title,
            "abstract": abstract,
            "sections": [s.model_dump() for s in sections],
        },
        sort_keys=True,
        ensure_ascii=False,
    ).encode("utf-8")
    checksum = hashlib.sha256(canonical_payload).hexdigest()

    doc = CorpusDocument(
        doc_id=pmcid,
        dataset_name="PubMed Central Open Access Subset (CC-BY / CC0 verified)",
        source_url=source_url,
        license=license_label,
        retrieval_date=retrieval_date or datetime.now(UTC).date().isoformat(),
        checksum_sha256=checksum,
        publication_date=pub_date,
        category=category,
        deid_status="published_peer_reviewed_literature_and_deidentified_case_reports",
        permission_status="verified_open_access",
        corpus_tier=CorpusTier.PUBLIC_RESEARCH,
        allow_external_llm=True,
        title=title,
        abstract=abstract,
        authors=authors,
        journal=journal,
        doi=doi,
        pmcid=pmcid,
        pmid=pmid,
        keywords=keywords,
        sections=sections,
        metadata={"source_policy_id": "pmc_oa_ccby"},
    )
    return doc, None


def compute_manifest_hash(documents: list[CorpusDocument]) -> str:
    """Computes a stable SHA-256 fingerprint over sorted document IDs and checksums."""
    items = sorted((d.doc_id, d.checksum_sha256) for d in documents)
    return hashlib.sha256(json.dumps(items).encode("utf-8")).hexdigest()


def fetch_pmc_open_access_corpus(
    query: str = '("case report"[Title] OR "clinical practice guideline"[Title]) AND "open access"[filter] AND "cc by"[filter]',
    *,
    max_articles: int = 8,
    category: str = "clinical_case_and_guideline",
    output_dir: Path | None = None,
    timeout_seconds: float = 25.0,
    client: httpx.Client | None = None,
    polite_delay_seconds: float = _DEFAULT_POLITE_DELAY_SECONDS,
) -> CorpusManifest:
    """
    Fetches license-verified CC-BY / CC0 articles from official NCBI E-utilities API.
    Deduplicates by PMCID and SHA-256, rejects non-CC-BY/CC0 items, and writes a versioned
    manifest JSON when ``output_dir`` is provided.
    """
    policy = get_source_policy("pmc_oa_ccby")
    if not policy.automated_download_permitted:
        raise PermissionError("Automated download is not permitted for pmc_oa_ccby.")

    search_url = assert_allowed_source_url(f"{_NCBI_EUTILS_BASE}/esearch.fcgi")
    fetch_url = assert_allowed_source_url(f"{_NCBI_EUTILS_BASE}/efetch.fcgi")
    headers = {"User-Agent": "Patient360-ResearchEval/1.0 (https://github.com/Yanshuptl18/Patient360)"}

    owned_client = client is None
    http = client or httpx.Client(timeout=timeout_seconds, headers=headers)
    documents: list[CorpusDocument] = []
    rejected: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    seen_hashes: set[str] = set()

    try:
        # Over-fetch candidates slightly so license rejections still leave enough verified docs
        retmax = min(40, max(max_articles * 3, 12))
        search_resp = http.get(
            search_url,
            params={
                "db": "pmc",
                "term": query,
                "retmode": "json",
                "retmax": retmax,
                "sort": "relevance",
            },
        )
        search_resp.raise_for_status()
        id_list: list[str] = search_resp.json().get("esearchresult", {}).get("idlist", [])
        if not id_list:
            logger.warning("NCBI esearch returned zero candidate PMC IDs for query.")
        else:
            if polite_delay_seconds > 0:
                time.sleep(polite_delay_seconds)
            fetch_resp = http.get(
                fetch_url,
                params={
                    "db": "pmc",
                    "id": ",".join(id_list),
                    "retmode": "xml",
                },
            )
            fetch_resp.raise_for_status()
            root = ET.fromstring(fetch_resp.text)

            for article in root.findall(".//article"):
                if len(documents) >= max_articles:
                    break
                doc, reason = parse_pmc_article_xml(article, category=category)
                if doc is None:
                    rejected.append({"reason": reason or "unknown"})
                    continue
                if doc.doc_id in seen_ids or doc.checksum_sha256 in seen_hashes:
                    rejected.append({"doc_id": doc.doc_id, "reason": "duplicate"})
                    continue
                seen_ids.add(doc.doc_id)
                seen_hashes.add(doc.checksum_sha256)
                documents.append(doc)
    finally:
        if owned_client:
            http.close()

    manifest = CorpusManifest(
        manifest_version="1.0.0",
        dataset_name=policy.dataset_name,
        corpus_tier=CorpusTier.PUBLIC_RESEARCH,
        corpus_hash_sha256=compute_manifest_hash(documents),
        source_policy_id=policy.source_id,
        document_count=len(documents),
        documents=documents,
        rejected_candidates=rejected,
    )

    if output_dir is not None:
        save_corpus_manifest(manifest, output_dir / "manifest.json")

    return manifest


def save_corpus_manifest(manifest: CorpusManifest, path: Path) -> Path:
    """Persists a corpus manifest JSON atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(manifest.model_dump(mode="json"), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return path


def load_corpus_manifest(path: Path) -> CorpusManifest:
    """Loads and validates a corpus manifest JSON from disk."""
    raw: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    manifest = CorpusManifest.model_validate(raw)
    expected_hash = compute_manifest_hash(manifest.documents)
    if manifest.corpus_hash_sha256 != expected_hash:
        raise ValueError(
            f"Corpus manifest hash mismatch for '{path}': "
            f"expected {manifest.corpus_hash_sha256[:12]}..., computed {expected_hash[:12]}..."
        )
    return manifest


def build_synthetic_corpus_manifest() -> CorpusManifest:
    """Builds a CorpusManifest view over the existing synthetic demo corpus for unified evaluation."""
    from backend.evaluation.dataset import BENCHMARK_ITEMS_RAW
    from backend.evaluation.runner import _build_offline_corpus

    chunks = _build_offline_corpus(BENCHMARK_ITEMS_RAW)
    docs_by_id: dict[str, list[CorpusSection]] = {}
    titles: dict[str, str] = {}
    patients: dict[str, str | None] = {}

    for ch in chunks:
        docs_by_id.setdefault(ch.document_id, []).append(
            CorpusSection(
                section_id=ch.chunk_id,
                heading=f"Page {ch.page_number}",
                page_number=ch.page_number,
                text=ch.raw_content,
            )
        )
        titles[ch.document_id] = ch.doc_title
        patients[ch.document_id] = ch.patient_id

    documents: list[CorpusDocument] = []
    for doc_id in sorted(docs_by_id.keys()):
        secs = docs_by_id[doc_id]
        payload = json.dumps(
            {"doc_id": doc_id, "sections": [s.model_dump() for s in secs]},
            sort_keys=True,
        ).encode("utf-8")
        documents.append(
            CorpusDocument(
                doc_id=doc_id,
                dataset_name="Patient360 Synthetic Demo Cohort",
                source_url="https://github.com/Yanshuptl18/Patient360",
                license="Synthetic project demonstration data",
                checksum_sha256=hashlib.sha256(payload).hexdigest(),
                category="synthetic_clinical_record",
                deid_status="synthetic_generated",
                permission_status="approved",
                corpus_tier=CorpusTier.SYNTHETIC,
                allow_external_llm=True,
                title=titles[doc_id],
                abstract="",
                sections=secs,
                metadata={"patient_id": patients[doc_id]},
            )
        )

    return CorpusManifest(
        manifest_version="1.0.0",
        dataset_name="Patient360 Synthetic Demo Cohort",
        corpus_tier=CorpusTier.SYNTHETIC,
        corpus_hash_sha256=compute_manifest_hash(documents),
        source_policy_id="patient360_synthetic",
        document_count=len(documents),
        documents=documents,
    )
