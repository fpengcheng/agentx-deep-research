"""Apply revision actions to produce the after report."""

from __future__ import annotations

import re

from open_deep_research.verifier.schemas import RevisionAction

TRAILING_SENTENCE_PUNCTUATION_RE = re.compile(r"([。.!?！？;；:：]+)(\s*)$")


def _format_evidence_suffix(evidence_ids: list[str]) -> str:
    if not evidence_ids:
        return ""
    return " " + "".join(_format_evidence_marker(evidence_id) for evidence_id in evidence_ids)


def _format_evidence_marker(evidence_id: str) -> str:
    if evidence_id.startswith("[[cite:") and evidence_id.endswith("]]"):
        return evidence_id
    if evidence_id.startswith("E") and evidence_id[1:].isdigit():
        return f"[{evidence_id}]"
    return f"[[cite:{evidence_id}]]"


def _append_citation_before_terminal_punctuation(text: str, evidence_ids: list[str]) -> str:
    suffix = _format_evidence_suffix(evidence_ids)
    if not suffix.strip() or suffix.strip() in text:
        return text
    match = TRAILING_SENTENCE_PUNCTUATION_RE.search(text)
    if not match:
        return text.rstrip() + suffix
    punct, trailing_space = match.groups()
    body = text[: match.start()].rstrip()
    return f"{body}{suffix}{punct}{trailing_space}"


def apply_revision_actions(
    before_report: str,
    actions: list[RevisionAction],
) -> str:
    """Apply minimal text revisions to the report."""

    after_report = before_report
    positional_actions = [
        action
        for action in actions
        if action.action != "VERIFY"
        and action.start_char is not None
        and action.end_char is not None
    ]
    positional_actions.sort(key=lambda action: int(action.start_char or 0), reverse=True)

    for action in positional_actions:
        start = int(action.start_char or 0)
        end = int(action.end_char or start)
        original = after_report[start:end]
        replacement = original
        if action.action == "ADD_CITATION":
            replacement = _append_citation_before_terminal_punctuation(
                original,
                action.evidence_ids,
            )
        elif action.action == "ADD_EXPLANATION":
            explanation = action.new_text or ""
            replacement = original.rstrip() + (" " + explanation if explanation else "")
            replacement = _append_citation_before_terminal_punctuation(
                replacement,
                action.evidence_ids,
            )
        elif action.action == "MODIFY":
            replacement = (action.new_text or action.old_text or original).strip()
            replacement = _append_citation_before_terminal_punctuation(
                replacement,
                action.evidence_ids,
            )
        elif action.action == "DELETE":
            replacement = ""
        elif action.action == "NEEDS_HUMAN_REVIEW":
            replacement = original
        after_report = after_report[:start] + replacement + after_report[end:]

    return after_report
