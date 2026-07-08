"""Ablation profile definitions for Evaluation v2."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

FEATURE_PROFILES: dict[str, dict[str, Any]] = {
    "A0": {
        "description": "baseline no_red_blue",
        "configurable": {
            "enable_dag_research_planning": False,
            "red_blue_enabled": False,
            "red_blue_mode": "off",
        },
    },
    "A1": {
        "description": "+ Evidence Memory",
        "configurable": {
            "enable_dag_research_planning": True,
            "enable_memory_recall": False,
            "enable_coverage_planner": False,
            "enable_retrieval_broker": False,
            "enable_gap_repair": False,
            "enable_coverage_aware_writer": False,
            "red_blue_enabled": False,
            "red_blue_mode": "off",
        },
    },
    "A2": {
        "description": "+ Coverage Planner",
        "configurable": {
            "enable_dag_research_planning": True,
            "enable_coverage_planner": True,
            "enable_retrieval_broker": False,
            "enable_memory_recall": False,
            "enable_gap_repair": False,
            "enable_coverage_aware_writer": False,
            "red_blue_enabled": False,
            "red_blue_mode": "off",
        },
    },
    "A3": {
        "description": "+ Retrieval Broker",
        "configurable": {
            "enable_dag_research_planning": True,
            "enable_coverage_planner": True,
            "enable_retrieval_broker": True,
            "enable_memory_recall": False,
            "enable_gap_repair": False,
            "enable_coverage_aware_writer": False,
            "red_blue_enabled": False,
            "red_blue_mode": "off",
        },
    },
    "A4": {
        "description": "+ Memory Recall",
        "configurable": {
            "enable_dag_research_planning": True,
            "enable_coverage_planner": True,
            "enable_retrieval_broker": True,
            "enable_memory_recall": True,
            "enable_gap_repair": False,
            "enable_coverage_aware_writer": False,
            "red_blue_enabled": False,
            "red_blue_mode": "off",
        },
    },
    "A5": {
        "description": "+ Gap Repair",
        "configurable": {
            "enable_dag_research_planning": True,
            "enable_coverage_planner": True,
            "enable_retrieval_broker": True,
            "enable_memory_recall": True,
            "enable_gap_repair": True,
            "enable_coverage_aware_writer": False,
            "red_blue_enabled": False,
            "red_blue_mode": "off",
        },
    },
    "A6": {
        "description": "+ Coverage-aware Writer",
        "configurable": {
            "enable_dag_research_planning": True,
            "enable_coverage_planner": True,
            "enable_retrieval_broker": True,
            "enable_memory_recall": True,
            "enable_gap_repair": True,
            "enable_coverage_aware_writer": True,
            "red_blue_enabled": False,
            "red_blue_mode": "off",
        },
    },
    "A7": {
        "description": "+ Red-Blue standard",
        "configurable": {
            "enable_dag_research_planning": True,
            "enable_coverage_planner": True,
            "enable_retrieval_broker": True,
            "enable_memory_recall": True,
            "enable_gap_repair": True,
            "enable_coverage_aware_writer": True,
            "red_blue_enabled": True,
            "red_blue_mode": "standard",
        },
    },
    "A8": {
        "description": "+ Red-Blue full experimental",
        "configurable": {
            "enable_dag_research_planning": True,
            "enable_coverage_planner": True,
            "enable_retrieval_broker": True,
            "enable_memory_recall": True,
            "enable_gap_repair": True,
            "enable_coverage_aware_writer": True,
            "red_blue_enabled": True,
            "red_blue_mode": "full",
        },
    },
}

SOURCE_FAMILY_PROFILES: dict[str, list[str]] = {
    "web_only": ["web"],
    "web_academic": ["web", "academic"],
    "web_mcp": ["web", "mcp"],
    "web_memory": ["web", "memory"],
    "web_academic_memory_mcp": ["web", "academic", "memory", "mcp"],
}

VERIFIER_PROFILES: dict[str, dict[str, Any]] = {
    "no_red_blue": {"red_blue_enabled": False, "red_blue_mode": "off"},
    "lite": {"red_blue_enabled": True, "red_blue_mode": "lite"},
    "standard": {"red_blue_enabled": True, "red_blue_mode": "standard"},
    "full": {"red_blue_enabled": True, "red_blue_mode": "full"},
}


def build_ablation_config(
    *,
    feature_profile: str = "A6",
    source_family_profile: str = "web_memory",
    verifier_profile: str = "no_red_blue",
    extra_configurable: dict[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    """Build one runnable-config override for a DRB-mini ablation cell."""

    if feature_profile not in FEATURE_PROFILES:
        raise ValueError(f"Unknown feature profile: {feature_profile}")
    if source_family_profile not in SOURCE_FAMILY_PROFILES:
        raise ValueError(f"Unknown source family profile: {source_family_profile}")
    if verifier_profile not in VERIFIER_PROFILES:
        raise ValueError(f"Unknown verifier profile: {verifier_profile}")

    configurable = deepcopy(FEATURE_PROFILES[feature_profile]["configurable"])
    configurable["retrieval_source_families"] = SOURCE_FAMILY_PROFILES[
        source_family_profile
    ]
    configurable.update(VERIFIER_PROFILES[verifier_profile])
    configurable.update(extra_configurable or {})
    return {"configurable": configurable}
