"""Phase 3 context assembly for workspace QA."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ContextAssemblyResult:
    system_prompt: str
    user_prompt: str
    evidence_chunk_ids: list[str]
    warnings: list[str]
    scope_label: str = "Workspace 资料"
    insufficient_evidence_message: str = "当前 Workspace 资料不足以支持该结论。"


class ContextAssembler:
    def assemble(
        self,
        *,
        question: str,
        resolved_query,
        recent_history: list[dict],
        explicit_messages: list[dict],
        evidence_pack,
        settings,
        workflow_context: str | None = None,
    ) -> ContextAssemblyResult:
        history_messages = recent_history[-settings.history_max_messages :]
        history_lines = [
            f"{msg['role']}: {msg['content']}"
            for msg in history_messages
            if str(msg.get("content") or "").strip()
        ]
        explicit_lines = [
            f"{msg['role']}: {msg['content']}"
            for msg in explicit_messages
            if str(msg.get("content") or "").strip()
        ]
        evidence_lines: list[str] = []
        for item in evidence_pack.selected_chunks:
            evidence_lines.extend(
                [
                    f"- chunk_id: {item.chunk_id}",
                    f"  source: {item.source_title or item.document_id}",
                    f"  text: {item.text}",
                ]
            )
            if item.parent_context:
                evidence_lines.append(f"  parent_context: {item.parent_context}")

        report_scoped = str(evidence_pack.retrieval_profile).startswith("report_scoped")
        scope_label = "当前报告证据" if report_scoped else "Workspace 资料"
        insufficient_message = (
            "当前报告证据不足以支持该结论。"
            if report_scoped
            else "当前 Workspace 资料不足以支持该结论。"
        )
        system_prompt = (
            f"你是一个{scope_label}问答助手。\n"
            "你只能使用本轮提供的 EvidencePack 支持事实性结论。\n"
            "如果提供了 Research Session Context，它只用于理解当前研究阶段、计划、运行状态和可用操作；"
            "不能把其中的过程性摘要当作外部事实证据。\n"
            "每个关键事实后必须使用 [[cite:chunk_id]] 。\n"
            "只能引用 EvidencePack 中出现的 chunk_id。\n"
            f"如果 EvidencePack 不足以支持用户问题，必须明确回答：{insufficient_message}"
        )
        user_prompt = "\n\n".join(
            [
                f"当前问题：{question}",
                f"检索查询：{resolved_query.retrieval_query}",
                "显式上下文：\n" + ("\n".join(explicit_lines) if explicit_lines else "(none)"),
                "最近历史：\n" + ("\n".join(history_lines) if history_lines else "(none)"),
                "Research Session Context：\n" + (workflow_context or "(none)"),
                "EvidencePack：\n" + ("\n".join(evidence_lines) if evidence_lines else "(empty)"),
            ]
        )
        return ContextAssemblyResult(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            evidence_chunk_ids=[item.chunk_id for item in evidence_pack.selected_chunks],
            warnings=list(evidence_pack.warnings),
            scope_label=scope_label,
            insufficient_evidence_message=insufficient_message,
        )
