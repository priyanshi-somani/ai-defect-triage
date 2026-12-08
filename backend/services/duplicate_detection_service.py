"""Deterministic offline duplicate defect detection and human confirmation service.

Addresses Requirements:
- FR-061: Deterministic multi-signal lexical duplicate detection (TF-IDF cosine,
  token overlap, error-code overlap, module match).
- FR-062: Persist and return top-N ranked DuplicateCandidate records with
  similarity_score, rank order, and human-readable overlap evidence.
- FR-063: Never auto-close, suppress, block creation of, or mutate Defect records.
- FR-064: Restrict OP_CONFIRM_DUPLICATE to ROLE_QA_TRIAGE or ROLE_ADMIN.
- FR-065: Persist human confirmation/dismissal metadata and immutable DefectHistory.
"""

from collections import Counter
from datetime import datetime, timezone
import logging
import math
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from backend.config import settings
from backend.models.defect import Defect
from backend.models.duplicate_candidate import DuplicateCandidate
from backend.models.enums import AuditActionType, DuplicateStatus
from backend.models.history import DefectHistory
from backend.models.user import User
from backend.schemas.duplicate import (
    DuplicateAnalysisResponse,
    DuplicateCandidateResponse,
    DuplicateDecisionRequest,
    DuplicateExplanation,
)

logger = logging.getLogger("duplicate.service")

# Version 2 initial heuristic weights chosen for deterministic, explainable
# duplicate ranking (not claimed to be statistically optimized).
WEIGHT_TFIDF_COSINE: float = 0.50
WEIGHT_TOKEN_JACCARD: float = 0.25
WEIGHT_ERROR_CODE_OVERLAP: float = 0.15
WEIGHT_MODULE_MATCH: float = 0.10

TITLE_TOKEN_WEIGHT: int = 2
MAX_SHARED_KEYWORDS: int = 15

STOPWORDS: Set[str] = {
    "a", "an", "and", "are", "as", "at", "be", "been", "before", "being",
    "but", "by", "can", "could", "did", "do", "does", "for", "from", "had",
    "has", "have", "if", "in", "into", "is", "it", "its", "no", "not", "of",
    "on", "or", "should", "that", "the", "these", "this", "those", "to",
    "until", "upon", "via", "was", "were", "when", "while", "will", "with",
    "would", "after",
}

STRUCTURED_ERROR_CODE_RE = re.compile(
    r"\b(?:ERR[_-][A-Za-z0-9_-]+|ERR\d{2,}|ECONN[A-Za-z0-9_]*|"
    r"SQLSTATE[_-]?[A-Za-z0-9]+|ORA-\d{3,6}|AUTH[_-]\d{3})\b",
    re.IGNORECASE,
)
HTTP_STATUS_CONTEXT_RE = re.compile(
    r"\b(?:http(?:\s+status)?|status(?:\s+code)?|error(?:\s+code)?)"
    r"\s*[:=#]?\s*(4\d{2}|5\d{2})\b",
    re.IGNORECASE,
)
EXCEPTION_CLASS_RE = re.compile(r"\b[A-Z][A-Za-z0-9]+(?:Error|Exception)\b")
TOKEN_RE = re.compile(r"[a-z0-9]+")


class DuplicateDetectionService:
    """Service providing deterministic lexical duplicate ranking and human confirmation."""

    @staticmethod
    def extract_error_codes(defect: Defect) -> Set[str]:
        """Extract normalized error codes conservatively from defect diagnostic text."""
        raw_text = " ".join(
            part
            for part in (
                defect.title,
                defect.description,
                defect.actual_result,
                defect.steps_to_reproduce,
            )
            if part
        )
        codes: Set[str] = set()

        for match in STRUCTURED_ERROR_CODE_RE.finditer(raw_text):
            codes.add(match.group(0).upper().replace("-", "_"))

        for match in HTTP_STATUS_CONTEXT_RE.finditer(raw_text):
            codes.add(f"HTTP_{match.group(1)}")

        for match in EXCEPTION_CLASS_RE.finditer(raw_text):
            codes.add(match.group(0).upper())

        return codes

    @staticmethod
    def tokenize_text(text: str) -> List[str]:
        """Normalize text into lowercase non-stopword alphanumeric tokens."""
        if not text:
            return []
        tokens: List[str] = []
        for token in TOKEN_RE.findall(text.lower()):
            if token in STOPWORDS:
                continue
            if len(token) < 2 and not token.isdigit():
                continue
            if token.isdigit() and len(token) < 3:
                continue
            tokens.append(token)
        return tokens

    @classmethod
    def extract_weighted_tokens(cls, defect: Defect) -> Tuple[List[str], Set[str]]:
        """Return title-weighted token list for TF-IDF and unique token set for Jaccard."""
        title_tokens = cls.tokenize_text(defect.title or "")
        body_text = " ".join(
            part
            for part in (
                defect.description,
                defect.actual_result,
                defect.expected_result,
                defect.steps_to_reproduce,
            )
            if part
        )
        body_tokens = cls.tokenize_text(body_text)
        weighted_tokens = (title_tokens * TITLE_TOKEN_WEIGHT) + body_tokens
        unique_tokens = set(title_tokens) | set(body_tokens)
        return weighted_tokens, unique_tokens

    @staticmethod
    def compute_corpus_idf(doc_tokens: Dict[str, List[str]]) -> Dict[str, float]:
        """Compute smoothed deterministic IDF weights across the defect corpus."""
        total_docs = len(doc_tokens)
        if total_docs == 0:
            return {}
        df_counts: Counter = Counter()
        for tokens in doc_tokens.values():
            for unique_tok in set(tokens):
                df_counts[unique_tok] += 1
        return {
            token: math.log((total_docs + 1.0) / (df + 1.0)) + 1.0
            for token, df in df_counts.items()
        }

    @staticmethod
    def build_tfidf_vector(tokens: Iterable[str], idf: Dict[str, float]) -> Dict[str, float]:
        """Build L2-normalized TF-IDF vector for a token sequence."""
        tf_counts = Counter(tokens)
        if not tf_counts:
            return {}
        total_terms = sum(tf_counts.values())
        vec: Dict[str, float] = {}
        norm_sq = 0.0
        for term, count in tf_counts.items():
            weight = (count / total_terms) * idf.get(term, 1.0)
            vec[term] = weight
            norm_sq += weight * weight
        norm = math.sqrt(norm_sq)
        if norm == 0.0:
            return {}
        return {term: val / norm for term, val in vec.items()}

    @staticmethod
    def cosine_similarity(vec_a: Dict[str, float], vec_b: Dict[str, float]) -> float:
        """Compute cosine similarity between two L2-normalized sparse vectors."""
        if not vec_a or not vec_b:
            return 0.0
        if len(vec_a) > len(vec_b):
            vec_a, vec_b = vec_b, vec_a
        dot = sum(val * vec_b.get(term, 0.0) for term, val in vec_a.items())
        return max(0.0, min(1.0, dot))

    @classmethod
    def score_pair(
        cls,
        source: Defect,
        candidate: Defect,
        source_vec: Dict[str, float],
        candidate_vec: Dict[str, float],
        source_unique_tokens: Set[str],
        candidate_unique_tokens: Set[str],
        source_codes: Set[str],
        candidate_codes: Set[str],
        threshold: float,
    ) -> Tuple[float, Dict]:
        """Compute deterministic similarity score and full explainability payload."""
        tfidf_cosine = cls.cosine_similarity(source_vec, candidate_vec)

        union_tokens = source_unique_tokens | candidate_unique_tokens
        shared_token_set = source_unique_tokens & candidate_unique_tokens
        token_jaccard = (len(shared_token_set) / len(union_tokens)) if union_tokens else 0.0

        matching_module = (
            (source.module or "").strip().lower() == (candidate.module or "").strip().lower()
            and bool((source.module or "").strip())
        )
        module_match_score = 1.0 if matching_module else 0.0

        shared_codes_set = source_codes & candidate_codes
        if not source_codes and not candidate_codes:
            # Neither defect specifies error codes: renormalize remaining heuristic weights
            error_code_overlap = 0.0
            remaining_sum = WEIGHT_TFIDF_COSINE + WEIGHT_TOKEN_JACCARD + WEIGHT_MODULE_MATCH
            w_tfidf = WEIGHT_TFIDF_COSINE / remaining_sum
            w_jaccard = WEIGHT_TOKEN_JACCARD / remaining_sum
            w_error = 0.0
            w_module = WEIGHT_MODULE_MATCH / remaining_sum
        else:
            # At least one defect contains error codes: missing codes count against duplication
            union_codes = source_codes | candidate_codes
            error_code_overlap = len(shared_codes_set) / len(union_codes)
            w_tfidf = WEIGHT_TFIDF_COSINE
            w_jaccard = WEIGHT_TOKEN_JACCARD
            w_error = WEIGHT_ERROR_CODE_OVERLAP
            w_module = WEIGHT_MODULE_MATCH

        raw_score = (
            (w_tfidf * tfidf_cosine)
            + (w_jaccard * token_jaccard)
            + (w_error * error_code_overlap)
            + (w_module * module_match_score)
        )
        similarity_score = round(max(0.0, min(1.0, raw_score)), 4)
        meets_threshold = similarity_score >= threshold

        shared_keywords = sorted(
            shared_token_set,
            key=lambda tok: (-(source_vec.get(tok, 0.0) + candidate_vec.get(tok, 0.0)), tok),
        )[:MAX_SHARED_KEYWORDS]

        explanation = {
            "matching_module": matching_module,
            "shared_keywords": shared_keywords,
            "shared_error_codes": sorted(shared_codes_set),
            "text_similarity": round(tfidf_cosine, 4),
            "tfidf_cosine": round(tfidf_cosine, 4),
            "token_jaccard": round(token_jaccard, 4),
            "error_code_overlap": round(error_code_overlap, 4),
            "module_match_score": round(module_match_score, 4),
            "similarity_score": similarity_score,
            "meets_threshold": meets_threshold,
            "weights_applied": {
                "tfidf_cosine": round(w_tfidf, 4),
                "token_jaccard": round(w_jaccard, 4),
                "error_code_overlap": round(w_error, 4),
                "module_match": round(w_module, 4),
            },
        }
        return similarity_score, explanation

    @staticmethod
    def _build_candidate_response(
        record: DuplicateCandidate,
        candidate_defect: Defect,
        rank: int,
        default_threshold: Optional[float] = None,
    ) -> DuplicateCandidateResponse:
        explanation_dict = dict(record.explanation or {})
        threshold_val = (
            default_threshold if default_threshold is not None else settings.AI_DUPLICATE_THRESHOLD
        )
        if "meets_threshold" not in explanation_dict:
            explanation_dict["meets_threshold"] = record.similarity_score >= threshold_val
        if "text_similarity" not in explanation_dict:
            explanation_dict["text_similarity"] = explanation_dict.get("tfidf_cosine", 0.0)
        if "tfidf_cosine" not in explanation_dict:
            explanation_dict["tfidf_cosine"] = explanation_dict.get("text_similarity", 0.0)
        if "token_jaccard" not in explanation_dict:
            explanation_dict["token_jaccard"] = 0.0
        if "error_code_overlap" not in explanation_dict:
            explanation_dict["error_code_overlap"] = 0.0
        if "module_match_score" not in explanation_dict:
            explanation_dict["module_match_score"] = (
                1.0 if explanation_dict.get("matching_module") else 0.0
            )
        if "similarity_score" not in explanation_dict:
            explanation_dict["similarity_score"] = record.similarity_score

        explanation_obj = DuplicateExplanation.model_validate(explanation_dict)
        return DuplicateCandidateResponse(
            id=record.id,
            rank=rank,
            source_defect_id=record.source_defect_id,
            candidate_defect_id=record.candidate_defect_id,
            candidate_title=candidate_defect.title,
            candidate_module=candidate_defect.module,
            candidate_status=candidate_defect.status,
            similarity_score=record.similarity_score,
            meets_threshold=explanation_obj.meets_threshold,
            explanation=explanation_obj,
            confirmed_status=DuplicateStatus(record.confirmed_status),
            confirmed_by=record.confirmed_by,
            confirmation_notes=record.confirmation_notes,
            created_at=record.created_at,
            confirmed_at=record.confirmed_at,
        )

    @classmethod
    def score_candidates_against_corpus(
        cls,
        source: Any,
        candidates: Iterable[Any],
        corpus: Sequence[Any],
        threshold: Optional[float] = None,
    ) -> List[Tuple[Any, float, Dict]]:
        """Score candidate defects against a source defect using corpus-wide TF-IDF."""
        effective_threshold = (
            threshold if threshold is not None else settings.AI_DUPLICATE_THRESHOLD
        )
        weighted_tokens_by_id: Dict[str, List[str]] = {}
        unique_tokens_by_id: Dict[str, Set[str]] = {}
        codes_by_id: Dict[str, Set[str]] = {}

        corpus_items = list(corpus)
        for item in corpus_items:
            weighted, unique = cls.extract_weighted_tokens(item)
            weighted_tokens_by_id[item.id] = weighted
            unique_tokens_by_id[item.id] = unique
            codes_by_id[item.id] = cls.extract_error_codes(item)

        idf = cls.compute_corpus_idf(weighted_tokens_by_id)
        vectors_by_id = {
            item.id: cls.build_tfidf_vector(weighted_tokens_by_id[item.id], idf)
            for item in corpus_items
        }

        scored: List[Tuple[Any, float, Dict]] = []
        for candidate in candidates:
            score, explanation = cls.score_pair(
                source=source,
                candidate=candidate,
                source_vec=vectors_by_id[source.id],
                candidate_vec=vectors_by_id[candidate.id],
                source_unique_tokens=unique_tokens_by_id[source.id],
                candidate_unique_tokens=unique_tokens_by_id[candidate.id],
                source_codes=codes_by_id[source.id],
                candidate_codes=codes_by_id[candidate.id],
                threshold=effective_threshold,
            )
            scored.append((candidate, score, explanation))

        return scored

    @classmethod
    def score_candidate_pair(
        cls,
        source: Any,
        candidate: Any,
        corpus: Sequence[Any],
        threshold: Optional[float] = None,
    ) -> Tuple[float, Dict]:
        """Public single-pair scoring entry point reusing production corpus TF-IDF logic."""
        scored = cls.score_candidates_against_corpus(
            source=source,
            candidates=[candidate],
            corpus=corpus,
            threshold=threshold,
        )
        _, score, explanation = scored[0]
        return score, explanation

    @classmethod
    def analyze_duplicates(
        cls,
        db: Session,
        defect_id: str,
        top_n: Optional[int] = None,
        threshold: Optional[float] = None,
    ) -> DuplicateAnalysisResponse:
        """Analyze all other defects, persist top-N ranked candidates, and preserve human decisions."""
        source_defect = db.query(Defect).filter(Defect.id == defect_id).first()
        if not source_defect:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Defect '{defect_id}' not found.",
            )

        effective_top_n = top_n if top_n is not None else settings.AI_DUPLICATE_TOP_N
        effective_threshold = (
            threshold if threshold is not None else settings.AI_DUPLICATE_THRESHOLD
        )

        all_defects = db.query(Defect).order_by(Defect.id.asc()).all()
        other_defects = [d for d in all_defects if d.id != source_defect.id]
        total_evaluated = len(other_defects)

        scored = cls.score_candidates_against_corpus(
            source=source_defect,
            candidates=other_defects,
            corpus=all_defects,
            threshold=effective_threshold,
        )

        scored.sort(key=lambda item: (-item[1], item[0].id))
        top_results = scored[:effective_top_n]
        selected_ids = {cand.id for cand, _, _ in top_results}

        existing_rows = (
            db.query(DuplicateCandidate)
            .filter(DuplicateCandidate.source_defect_id == source_defect.id)
            .all()
        )
        existing_by_cand_id = {row.candidate_defect_id: row for row in existing_rows}

        # Remove stale undecided CANDIDATE rows no longer in top-N; preserve human decisions
        for row in existing_rows:
            if (
                row.candidate_defect_id not in selected_ids
                and row.confirmed_status == DuplicateStatus.CANDIDATE.value
            ):
                db.delete(row)

        persisted_records: List[Tuple[DuplicateCandidate, Defect]] = []
        for candidate, score, explanation in top_results:
            existing = existing_by_cand_id.get(candidate.id)
            if existing is not None:
                if existing.confirmed_status == DuplicateStatus.CANDIDATE.value:
                    existing.similarity_score = score
                    existing.explanation = explanation
                persisted_records.append((existing, candidate))
            else:
                new_record = DuplicateCandidate(
                    source_defect_id=source_defect.id,
                    candidate_defect_id=candidate.id,
                    similarity_score=score,
                    explanation=explanation,
                    confirmed_status=DuplicateStatus.CANDIDATE.value,
                )
                db.add(new_record)
                persisted_records.append((new_record, candidate))

        db.commit()
        for record, _ in persisted_records:
            db.refresh(record)

        # Deterministic sort order in response
        persisted_records.sort(
            key=lambda pair: (-pair[0].similarity_score, pair[0].candidate_defect_id)
        )
        candidate_responses = [
            cls._build_candidate_response(
                record=record,
                candidate_defect=cand_defect,
                rank=idx,
                default_threshold=effective_threshold,
            )
            for idx, (record, cand_defect) in enumerate(persisted_records, start=1)
        ]

        return DuplicateAnalysisResponse(
            source_defect_id=source_defect.id,
            threshold=effective_threshold,
            top_n=effective_top_n,
            total_evaluated=total_evaluated,
            candidates=candidate_responses,
        )

    @classmethod
    def get_duplicate_candidates(
        cls, db: Session, defect_id: str
    ) -> List[DuplicateCandidateResponse]:
        """Retrieve persisted ranked duplicate candidates for a defect."""
        source_defect = db.query(Defect).filter(Defect.id == defect_id).first()
        if not source_defect:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Defect '{defect_id}' not found.",
            )

        rows = (
            db.query(DuplicateCandidate)
            .filter(DuplicateCandidate.source_defect_id == defect_id)
            .order_by(
                DuplicateCandidate.similarity_score.desc(),
                DuplicateCandidate.candidate_defect_id.asc(),
            )
            .all()
        )
        if not rows:
            return []

        candidate_ids = [row.candidate_defect_id for row in rows]
        defects_by_id = {
            d.id: d
            for d in db.query(Defect).filter(Defect.id.in_(candidate_ids)).all()
        }

        responses: List[DuplicateCandidateResponse] = []
        for rank_idx, row in enumerate(rows, start=1):
            cand_defect = defects_by_id.get(row.candidate_defect_id)
            if cand_defect is None:
                continue
            responses.append(
                cls._build_candidate_response(
                    record=row,
                    candidate_defect=cand_defect,
                    rank=rank_idx,
                )
            )
        return responses

    @classmethod
    def decide_duplicate_candidate(
        cls,
        db: Session,
        candidate_id: int,
        request: DuplicateDecisionRequest,
        current_user: User,
    ) -> DuplicateCandidateResponse:
        """Record QA/Admin confirmation or dismissal with immutable DefectHistory audit."""
        record = (
            db.query(DuplicateCandidate)
            .filter(DuplicateCandidate.id == candidate_id)
            .first()
        )
        if not record:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Duplicate candidate '{candidate_id}' not found.",
            )

        # Double-decision guard: reject if already confirmed or dismissed
        if record.confirmed_status != DuplicateStatus.CANDIDATE.value:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Duplicate candidate '{candidate_id}' already has decision "
                    f"'{record.confirmed_status}' and cannot be decided again."
                ),
            )

        source_defect = db.query(Defect).filter(Defect.id == record.source_defect_id).first()
        candidate_defect = (
            db.query(Defect).filter(Defect.id == record.candidate_defect_id).first()
        )
        if not source_defect or not candidate_defect:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Associated source or candidate defect no longer exists.",
            )

        old_status = record.confirmed_status
        new_status = request.decision
        action_type = (
            AuditActionType.DUPLICATE_CONFIRMED.value
            if new_status == DuplicateStatus.CONFIRMED_DUPLICATE.value
            else AuditActionType.DUPLICATE_DISMISSED.value
        )

        record.confirmed_status = new_status
        record.confirmed_by = current_user.id
        record.confirmed_at = datetime.now(timezone.utc)
        record.confirmation_notes = request.confirmation_notes

        # Append immutable DefectHistory without mutating or incrementing source_defect
        history = DefectHistory(
            defect_id=source_defect.id,
            changed_by_user_id=current_user.id,
            action_type=action_type,
            field_name=f"duplicate_candidate:{record.candidate_defect_id}",
            old_value=old_status,
            new_value=new_status,
            version_snapshot=source_defect.version,
        )
        db.add(history)
        db.commit()
        db.refresh(record)

        logger.info(
            "DUPLICATE_DECISION: Candidate id=%d (%s -> %s) set to %s by user '%s'",
            record.id,
            record.source_defect_id,
            record.candidate_defect_id,
            new_status,
            current_user.username,
        )

        ordered_rows = (
            db.query(DuplicateCandidate)
            .filter(DuplicateCandidate.source_defect_id == record.source_defect_id)
            .order_by(
                DuplicateCandidate.similarity_score.desc(),
                DuplicateCandidate.candidate_defect_id.asc(),
            )
            .all()
        )
        rank = next(
            (idx for idx, row in enumerate(ordered_rows, start=1) if row.id == record.id),
            1,
        )
        return cls._build_candidate_response(
            record=record,
            candidate_defect=candidate_defect,
            rank=rank,
        )
