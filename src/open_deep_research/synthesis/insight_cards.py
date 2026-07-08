"""Build lightweight Insight Cards from coverage synthesis artifacts."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

SupportStatus = Literal["supported", "weak", "gap"]


@dataclass
class InsightCard:
    """Structured analytical unit consumed by the final writer."""

    insight_id: str
    coverage_ids: list[str]
    dimension: str
    mechanism: str
    problem_solved: str
    baseline_or_prior_approach: str
    key_difference: str
    tradeoff_or_limitation: str
    judgment: str
    evidence_ids: list[str]
    support_status: SupportStatus
    confidence: float
    section_hint: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


PROTOCOL_CARD_SPECS = [
    {
        "dimension": "mechanism_level_comparison",
        "section_hint": "Mechanism-level Comparison",
        "keywords": ["layer", "architecture", "purpose", "objective", "tool", "agent"],
        "mechanism": "Compare the protocol layer each standard occupies and the control object each protocol models.",
        "problem_solved": "Prevent a shallow framing where A2A and MCP are treated as interchangeable protocol competitors.",
        "baseline": "Single-agent tool integration or generic API comparison.",
        "difference": "MCP standardizes tool/context access for a host agent; A2A standardizes delegation and accountability between autonomous agents.",
        "tradeoff": "The layer distinction is useful, but real products can blur boundaries when remote tools behave like agents.",
        "judgment": "A2A should be analyzed as a delegation/accountability layer that complements MCP's tool/context layer.",
    },
    {
        "dimension": "innovation_justification",
        "section_hint": "Innovation Assessment",
        "keywords": ["agent card", "discovery", "capability", "metadata"],
        "mechanism": "Analyze Agent Card as a machine-readable capability and policy description for agent discovery.",
        "problem_solved": "Reduce brittle pairwise integrations by making agent capabilities discoverable before delegation.",
        "baseline": "Static API docs, service registries, or MCP tool/resource listings.",
        "difference": "Agent Card describes an autonomous service endpoint in terms of agent capability, interaction modes, and trust metadata rather than only callable tools.",
        "tradeoff": "Capability declarations can become stale, overbroad, or malicious unless trust and verification are handled outside the card.",
        "judgment": "Agent Card is most innovative when treated as capability discovery plus trust bootstrapping, not merely as a service description file.",
    },
    {
        "dimension": "innovation_justification",
        "section_hint": "Innovation Assessment",
        "keywords": ["task lifecycle", "lifecycle", "delegation", "status", "progress"],
        "mechanism": "Analyze A2A task lifecycle as the protocol object that makes delegated work observable.",
        "problem_solved": "Long-running agent work needs status, cancellation, artifacts, and completion semantics across agent boundaries.",
        "baseline": "Short-lived tool calls, ad hoc webhooks, or host-local workflow state.",
        "difference": "A2A makes delegated work a first-class task with state transitions instead of hiding work inside a single tool invocation.",
        "tradeoff": "Task state improves observability but introduces consistency, idempotency, retry, and cancellation semantics that implementations must define carefully.",
        "judgment": "Task lifecycle is a core A2A insight because it turns collaboration from message exchange into accountable delegation.",
    },
    {
        "dimension": "problem_solution_mapping",
        "section_hint": "Problem-Solution Map",
        "keywords": ["problem", "fragmentation", "interoperability", "integration", "vendor"],
        "mechanism": "Map each A2A mechanism to the concrete integration problem it addresses.",
        "problem_solved": "Clarify which pain points A2A actually solves: discovery, delegation, context continuity, and cross-vendor interoperability.",
        "baseline": "Custom pairwise integrations and single-agent orchestration patterns.",
        "difference": "A2A standardizes peer-agent collaboration while MCP standardizes access to tools and data sources.",
        "tradeoff": "A2A does not remove the need for MCP-style tool grounding and can add governance complexity.",
        "judgment": "A2A's value is strongest where multiple specialized agents must coordinate across organizational or vendor boundaries.",
    },
    {
        "dimension": "tradeoff_analysis",
        "section_hint": "Trade-offs and Failure Modes",
        "keywords": ["security", "risk", "trust", "auth", "limitation", "challenge"],
        "mechanism": "Identify the new failure modes created by agent-to-agent delegation.",
        "problem_solved": "Avoid presenting A2A as pure interoperability upside without security and governance costs.",
        "baseline": "Host-controlled tool authorization where a single application mediates tool calls.",
        "difference": "A2A shifts trust from tool permissioning to peer-agent identity, capability claims, and delegated authority.",
        "tradeoff": "Agent Card poisoning, authority confusion, prompt injection propagation, and audit complexity can grow with interoperability.",
        "judgment": "A2A's adoption depends as much on trust governance as on transport or message schema design.",
    },
    {
        "dimension": "strategic_implication",
        "section_hint": "Strategic Implications",
        "keywords": ["complement", "together", "stack", "ecosystem", "future"],
        "mechanism": "Synthesize how MCP and A2A combine into a layered agent infrastructure stack.",
        "problem_solved": "Explain the connection between protocols rather than stopping at a difference table.",
        "baseline": "Choosing one protocol as a winner or treating them as redundant.",
        "difference": "MCP gives an agent tools and context; A2A lets capable agents delegate work to one another.",
        "tradeoff": "Layering improves modularity but may require gateways, policy mediation, and shared observability across protocols.",
        "judgment": "The likely future is layered coexistence and gateway patterns, not direct replacement of MCP by A2A.",
    },
]


def build_insight_cards(
    *,
    insight_plan: dict[str, Any],
    coverage_trace: dict[str, Any],
    synthesis_findings: list[dict[str, Any]],
    coverage_evidence_packs: list[dict[str, Any]],
    max_cards: int,
) -> list[InsightCard]:
    """Build deterministic cards from existing evidence-bearing artifacts."""

    if not insight_plan:
        return []
    if insight_plan.get("task_archetype") == "protocol_comparison":
        return _build_protocol_cards(
            coverage_trace=coverage_trace,
            synthesis_findings=synthesis_findings,
            max_cards=max_cards,
        )
    return _build_general_cards(
        synthesis_findings=synthesis_findings,
        coverage_evidence_packs=coverage_evidence_packs,
        max_cards=max_cards,
    )


def _build_protocol_cards(
    *,
    coverage_trace: dict[str, Any],
    synthesis_findings: list[dict[str, Any]],
    max_cards: int,
) -> list[InsightCard]:
    cards: list[InsightCard] = []
    for index, spec in enumerate(PROTOCOL_CARD_SPECS[:max_cards], start=1):
        matches = _matching_findings(
            findings=synthesis_findings,
            keywords=spec["keywords"],
        )
        if not matches:
            matches = synthesis_findings[:2]
        evidence_ids = _collect_evidence_ids(matches)
        coverage_ids = _collect_coverage_ids(matches)
        support_status = _support_status(
            coverage_trace=coverage_trace,
            coverage_ids=coverage_ids,
            evidence_ids=evidence_ids,
        )
        cards.append(
            InsightCard(
                insight_id=f"INSIGHT_{index:03d}",
                coverage_ids=coverage_ids,
                dimension=str(spec["dimension"]),
                mechanism=str(spec["mechanism"]),
                problem_solved=str(spec["problem_solved"]),
                baseline_or_prior_approach=str(spec["baseline"]),
                key_difference=str(spec["difference"]),
                tradeoff_or_limitation=str(spec["tradeoff"]),
                judgment=str(spec["judgment"]),
                evidence_ids=evidence_ids,
                support_status=support_status,
                confidence=_confidence_for_status(support_status),
                section_hint=str(spec["section_hint"]),
                metadata={"source": "protocol_comparison_template"},
            )
        )
    return cards


def _build_general_cards(
    *,
    synthesis_findings: list[dict[str, Any]],
    coverage_evidence_packs: list[dict[str, Any]],
    max_cards: int,
) -> list[InsightCard]:
    cards: list[InsightCard] = []
    packs_by_coverage = {
        str(pack.get("coverage_id")): pack for pack in coverage_evidence_packs
    }
    for index, finding in enumerate(synthesis_findings[:max_cards], start=1):
        coverage_ids = [str(cid) for cid in finding.get("coverage_ids", [])]
        evidence_ids = [str(eid) for eid in finding.get("evidence_ids", [])]
        missing_details = [
            detail
            for coverage_id in coverage_ids
            for detail in packs_by_coverage.get(coverage_id, {}).get("missing_details", [])
        ]
        support_status: SupportStatus = "supported" if evidence_ids else "gap"
        cards.append(
            InsightCard(
                insight_id=f"INSIGHT_{index:03d}",
                coverage_ids=coverage_ids,
                dimension="evidence_synthesis",
                mechanism=str(finding.get("statement") or "Synthesize the covered evidence."),
                problem_solved="Answer the corresponding coverage requirement with explicit analytical structure.",
                baseline_or_prior_approach="A flat summary of evidence without interpretation.",
                key_difference="The card asks the writer to connect evidence to implications and limits.",
                tradeoff_or_limitation="; ".join(missing_details or finding.get("limitations", []))
                or "No specific limitation was detected in the coverage trace.",
                judgment="Use the evidence to state a bounded conclusion and avoid unsupported extrapolation.",
                evidence_ids=evidence_ids,
                support_status=support_status,
                confidence=_confidence_for_status(support_status),
                section_hint=finding.get("recommended_report_section"),
                metadata={"source": "synthesis_finding"},
            )
        )
    return cards


def _matching_findings(
    *,
    findings: list[dict[str, Any]],
    keywords: list[str],
) -> list[dict[str, Any]]:
    matches = []
    for finding in findings:
        haystack = " ".join(
            [
                str(finding.get("statement", "")),
                str(finding.get("recommended_report_section", "")),
                " ".join(str(cid) for cid in finding.get("coverage_ids", [])),
            ]
        ).lower()
        if any(keyword.lower() in haystack for keyword in keywords):
            matches.append(finding)
    return matches


def _collect_evidence_ids(findings: list[dict[str, Any]]) -> list[str]:
    seen: set[str] = set()
    evidence_ids: list[str] = []
    for finding in findings:
        for evidence_id in finding.get("evidence_ids", []):
            normalized = str(evidence_id)
            if normalized and normalized not in seen:
                seen.add(normalized)
                evidence_ids.append(normalized)
    return evidence_ids[:8]


def _collect_coverage_ids(findings: list[dict[str, Any]]) -> list[str]:
    seen: set[str] = set()
    coverage_ids: list[str] = []
    for finding in findings:
        for coverage_id in finding.get("coverage_ids", []):
            normalized = str(coverage_id)
            if normalized and normalized not in seen:
                seen.add(normalized)
                coverage_ids.append(normalized)
    return coverage_ids[:4]


def _support_status(
    *,
    coverage_trace: dict[str, Any],
    coverage_ids: list[str],
    evidence_ids: list[str],
) -> SupportStatus:
    if not evidence_ids:
        return "gap"
    status_by_coverage = {
        str(item.get("coverage_id")): str(item.get("status", "unknown"))
        for item in coverage_trace.get("items", [])
    }
    statuses = {status_by_coverage.get(coverage_id, "unknown") for coverage_id in coverage_ids}
    if statuses & {"missing", "contradicted"}:
        return "gap"
    if statuses & {"weak", "unknown"}:
        return "weak"
    return "supported"


def _confidence_for_status(status: SupportStatus) -> float:
    if status == "supported":
        return 0.85
    if status == "weak":
        return 0.55
    return 0.2
