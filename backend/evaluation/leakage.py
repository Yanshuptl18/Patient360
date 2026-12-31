"""Deduplication, strict document-level splitting, and leakage verification for RAG evaluation."""

import hashlib
import random
import re
from dataclasses import dataclass

from backend.corpus.models import CorpusDocument

EVALUATOR_VERSION = "2.0.0"
PROMPT_VERSION = "grounded-v1"


@dataclass(frozen=True)
class DocumentSplitResult:
    """Disjoint document-level train/dev/eval partitions with zero chunk overlap."""

    train: list[CorpusDocument]
    dev: list[CorpusDocument]
    eval: list[CorpusDocument]
    duplicates_removed: int
    random_seed: int


def _title_fingerprint(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", title.lower())


def deduplicate_documents(
    documents: list[CorpusDocument],
) -> tuple[list[CorpusDocument], int]:
    """Removes duplicate documents by SHA-256 checksum, doc_id, or normalized title."""
    unique: list[CorpusDocument] = []
    seen_ids: set[str] = set()
    seen_hashes: set[str] = set()
    seen_titles: set[str] = set()
    removed = 0

    for doc in documents:
        title_fp = _title_fingerprint(doc.title)
        if (
            doc.doc_id in seen_ids
            or doc.checksum_sha256 in seen_hashes
            or (title_fp and title_fp in seen_titles)
        ):
            removed += 1
            continue
        seen_ids.add(doc.doc_id)
        seen_hashes.add(doc.checksum_sha256)
        if title_fp:
            seen_titles.add(title_fp)
        unique.append(doc)

    return unique, removed


def split_documents_leakage_free(
    documents: list[CorpusDocument],
    *,
    train_ratio: float = 0.0,
    dev_ratio: float = 0.25,
    eval_ratio: float = 0.75,
    seed: int = 42,
) -> DocumentSplitResult:
    """
    Deduplicates documents first, then performs a deterministic document-level split so
    no chunks from the same source document can ever appear in multiple partitions.
    """
    total_ratio = train_ratio + dev_ratio + eval_ratio
    if abs(total_ratio - 1.0) > 1e-6:
        raise ValueError("train_ratio + dev_ratio + eval_ratio must equal 1.0")

    unique_docs, removed = deduplicate_documents(documents)
    ordered = sorted(unique_docs, key=lambda d: d.doc_id)
    rng = random.Random(seed)
    rng.shuffle(ordered)

    n = len(ordered)
    if n == 0:
        return DocumentSplitResult(train=[], dev=[], eval=[], duplicates_removed=removed, random_seed=seed)

    if n == 1:
        return DocumentSplitResult(train=[], dev=[], eval=ordered, duplicates_removed=removed, random_seed=seed)

    n_train = int(round(n * train_ratio))
    n_dev = int(round(n * dev_ratio))
    # Guarantee at least 1 document in held-out eval when documents exist
    if n_train + n_dev >= n:
        if n_dev > 0:
            n_dev -= 1
        elif n_train > 0:
            n_train -= 1

    train = ordered[:n_train]
    dev = ordered[n_train : n_train + n_dev]
    eval_docs = ordered[n_train + n_dev :]

    result = DocumentSplitResult(
        train=train,
        dev=dev,
        eval=eval_docs,
        duplicates_removed=removed,
        random_seed=seed,
    )
    verify_no_leakage(result)
    return result


def verify_no_leakage(split: DocumentSplitResult) -> dict[str, int]:
    """Raises ValueError if any document ID, checksum, or section ID crosses split boundaries."""
    partitions = {
        "train": split.train,
        "dev": split.dev,
        "eval": split.eval,
    }
    id_sets = {name: {d.doc_id for d in docs} for name, docs in partitions.items()}
    hash_sets = {name: {d.checksum_sha256 for d in docs} for name, docs in partitions.items()}
    sec_sets = {
        name: {s.section_id for d in docs for s in d.sections}
        for name, docs in partitions.items()
    }

    pairs = [("train", "dev"), ("train", "eval"), ("dev", "eval")]
    for a, b in pairs:
        doc_overlap = id_sets[a] & id_sets[b]
        hash_overlap = hash_sets[a] & hash_sets[b]
        sec_overlap = sec_sets[a] & sec_sets[b]
        if doc_overlap or hash_overlap or sec_overlap:
            raise ValueError(
                f"Evaluation leakage detected between {a} and {b}: "
                f"docs={len(doc_overlap)}, hashes={len(hash_overlap)}, sections={len(sec_overlap)}"
            )

    return {
        "train_docs": len(split.train),
        "dev_docs": len(split.dev),
        "eval_docs": len(split.eval),
        "cross_split_doc_overlap": 0,
        "cross_split_checksum_overlap": 0,
        "cross_split_section_overlap": 0,
        "duplicates_removed": split.duplicates_removed,
    }


def compute_dataset_version(doc_ids: list[str], seed: int, generator_version: str = EVALUATOR_VERSION) -> str:
    """Computes a reproducible version identifier for a generated evaluation snapshot."""
    payload = f"{generator_version}|seed={seed}|{','.join(sorted(doc_ids))}"
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:10]
    return f"auto-v{generator_version}-{digest}"
