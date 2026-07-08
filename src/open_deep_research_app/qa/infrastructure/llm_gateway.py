"""Phase 3 QA model gateway with conservative local fallback."""

from __future__ import annotations

from langchain_core.messages import HumanMessage, SystemMessage

from open_deep_research.utils import build_chat_model, get_api_key_for_model
from open_deep_research_app.qa.domain.models import QAAnswerDraft


class WorkspaceQALLMGateway:
    async def generate(
        self,
        *,
        context,
        settings,
    ) -> QAAnswerDraft:
        model_name = (settings.model or "").strip()
        if model_name and model_name != "default":
            model = build_chat_model(
                model_name,
                settings.max_answer_tokens,
                get_api_key_for_model(model_name, {"configurable": {}}),
                tags=["langsmith:nostream"],
            )
            response = await model.ainvoke(
                [
                    SystemMessage(content=context.system_prompt),
                    HumanMessage(content=context.user_prompt),
                ]
            )
            return QAAnswerDraft(answer_markdown=str(response.content))

        if not context.evidence_chunk_ids:
            return QAAnswerDraft(
                answer_markdown=context.insufficient_evidence_message,
                insufficient_evidence=True,
            )

        lines = [f"根据{context.scope_label}，可以确认以下信息："]
        for chunk_id, evidence_line in zip(
            context.evidence_chunk_ids[:2],
            context.user_prompt.split("EvidencePack：\n", 1)[-1].splitlines(),
            strict=False,
        ):
            if evidence_line.strip():
                lines.append(f"- {evidence_line.strip()} [[cite:{chunk_id}]]")
        return QAAnswerDraft(
            answer_markdown="\n".join(lines),
            insufficient_evidence=False,
        )
