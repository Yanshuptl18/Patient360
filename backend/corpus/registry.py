"""Verified registry of clinical corpus sources and their exact legal/privacy constraints."""

from backend.corpus.models import CorpusSourcePolicy, CorpusTier

PUBLIC_CORPUS_SOURCES: dict[str, CorpusSourcePolicy] = {
    "patient360_synthetic": CorpusSourcePolicy(
        source_id="patient360_synthetic",
        dataset_name="Patient360 Synthetic Demo Cohort",
        owner="Patient360 Project",
        official_url="https://github.com/Yanshuptl18/Patient360",
        api_url=None,
        license="Project synthetic demonstration data (no real patient records)",
        commercial_or_portfolio_use_allowed=True,
        redistribution_allowed=True,
        contains_patient_level_records=False,
        deidentification_status="synthetic_generated",
        credentials_required=False,
        automated_download_permitted=True,
        permission_status="approved",
        corpus_tier=CorpusTier.SYNTHETIC,
        allow_external_llm=True,
        notes="10 curated synthetic PDFs and 150 synthetic benchmark questions. Never represents real patients.",
    ),
    "pmc_oa_ccby": CorpusSourcePolicy(
        source_id="pmc_oa_ccby",
        dataset_name="PubMed Central Open Access Subset (CC-BY / CC0 verified)",
        owner="National Library of Medicine (NLM / NCBI)",
        official_url="https://pmc.ncbi.nlm.nih.gov/tools/openftlist/",
        api_url="https://eutils.ncbi.nlm.nih.gov/entrez/eutils/",
        license="Per-article Creative Commons CC-BY or CC0 (strictly verified in XML before ingestion)",
        commercial_or_portfolio_use_allowed=True,
        redistribution_allowed=True,
        contains_patient_level_records=False,
        deidentification_status="published_peer_reviewed_literature_and_deidentified_case_reports",
        credentials_required=False,
        automated_download_permitted=True,
        permission_status="approved",
        corpus_tier=CorpusTier.PUBLIC_RESEARCH,
        allow_external_llm=True,
        notes=(
            "Uses official NCBI E-utilities within the <= 3 req/sec guideline (no scraping). "
            "Loader verifies explicit CC-BY or CC0 license tags and rejects CC-BY-NC, CC-BY-ND, "
            "and unclear licenses automatically. Attribution metadata is preserved on every document."
        ),
    ),
    "physionet_mimic_iv": CorpusSourcePolicy(
        source_id="physionet_mimic_iv",
        dataset_name="MIMIC-IV / Credentialed PhysioNet Clinical Datasets",
        owner="MIT Laboratory for Computational Physiology / PhysioNet",
        official_url="https://physionet.org/content/mimiciv/",
        api_url=None,
        license="PhysioNet Credentialed Health Data License (CITI training + DUA required)",
        commercial_or_portfolio_use_allowed=False,
        redistribution_allowed=False,
        contains_patient_level_records=True,
        deidentification_status="hipaa_safe_harbor_deidentified_credentialed_only",
        credentials_required=True,
        automated_download_permitted=False,
        permission_status="restricted_not_authorized",
        corpus_tier=CorpusTier.PRIVATE_CLINICAL,
        allow_external_llm=False,
        notes=(
            "DOCUMENTED ONLY — NOT DOWNLOADED OR USED. Requires individual credentialing, CITI training, "
            "and a signed PhysioNet Data Use Agreement. Third-party LLM APIs (e.g., Gemini) are prohibited "
            "under standard PhysioNet DUAs without explicit approved endpoints."
        ),
    ),
    "authorized_private_clinical": CorpusSourcePolicy(
        source_id="authorized_private_clinical",
        dataset_name="Authorized Private Clinical Corpus (Optional / Not Configured)",
        owner="Deploying Organization",
        official_url="N/A",
        api_url=None,
        license="Organization-controlled clinical data agreement",
        commercial_or_portfolio_use_allowed=False,
        redistribution_allowed=False,
        contains_patient_level_records=True,
        deidentification_status="requires_local_governance_and_verification",
        credentials_required=True,
        automated_download_permitted=False,
        permission_status="manual_review_required",
        corpus_tier=CorpusTier.PRIVATE_CLINICAL,
        allow_external_llm=False,
        notes="Kept logically isolated. Never sent to external LLM APIs and never bundled in public repository.",
    ),
}


def get_source_policy(source_id: str) -> CorpusSourcePolicy:
    """Returns a registered corpus source policy or raises KeyError."""
    if source_id not in PUBLIC_CORPUS_SOURCES:
        raise KeyError(f"Unknown corpus source policy: '{source_id}'")
    return PUBLIC_CORPUS_SOURCES[source_id]
