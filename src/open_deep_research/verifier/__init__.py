"""Red-Blue verifier package."""

from open_deep_research.verifier.active_search import (
    build_fact_check_query,
    claim_repair_source_stage,
    run_active_search_for_claims,
    select_active_search_candidates,
)
from open_deep_research.verifier.iterative_retrieval import run_iterative_retrieval
from open_deep_research.verifier.pipeline import run_red_blue_verifier
from open_deep_research.verifier.schemas import (
    ActiveSearchCandidate,
    ActiveSearchRecord,
    ActiveSearchResult,
    AtomicClaim,
    BoundEvidence,
    ClaimEvidenceBinding,
    IterativeRetrievalClaimRecord,
    IterativeRetrievalResult,
    IterativeRetrievalRound,
    RedBlueResult,
    RedVerdict,
    RevisionAction,
    RuleScanResult,
)

__all__ = [
    "ActiveSearchCandidate",
    "ActiveSearchRecord",
    "ActiveSearchResult",
    "IterativeRetrievalClaimRecord",
    "IterativeRetrievalResult",
    "IterativeRetrievalRound",
    "AtomicClaim",
    "BoundEvidence",
    "ClaimEvidenceBinding",
    "RedBlueResult",
    "RedVerdict",
    "RevisionAction",
    "RuleScanResult",
    "build_fact_check_query",
    "claim_repair_source_stage",
    "run_red_blue_verifier",
    "run_active_search_for_claims",
    "run_iterative_retrieval",
    "select_active_search_candidates",
]
