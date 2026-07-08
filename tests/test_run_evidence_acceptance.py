from importlib import util
from pathlib import Path

import pytest

MODULE_PATH = (
    Path(__file__).resolve().parents[1] / "scripts" / "run_evidence_acceptance.py"
)
SPEC = util.spec_from_file_location("run_evidence_acceptance", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
MODULE = util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_resolve_question_by_id_uses_catalog_query(tmp_path: Path):
    catalog_path = tmp_path / "questions.jsonl"
    catalog_path.write_text(
        '{"id":"drb_069","source":"DeepResearch Bench","topic":"Software Development","language":"en","query":"A2A vs MCP"}\n',
        encoding="utf-8",
    )

    question, metadata = MODULE.resolve_question(
        question_text=None,
        question_id="drb_069",
        question_catalog=str(catalog_path),
    )

    assert question == "A2A vs MCP"
    assert metadata["id"] == "drb_069"
    assert metadata["source"] == "DeepResearch Bench"
    assert metadata["topic"] == "Software Development"
    assert metadata["language"] == "en"
    assert metadata["catalog_path"] == str(catalog_path)


def test_resolve_question_id_not_found_raises_clear_error(tmp_path: Path):
    catalog_path = tmp_path / "questions.jsonl"
    catalog_path.write_text(
        '{"id":"drb_008","query":"other"}\n',
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Question id 'drb_069' not found"):
        MODULE.resolve_question(
            question_text=None,
            question_id="drb_069",
            question_catalog=str(catalog_path),
        )


def test_question_text_overrides_question_id(tmp_path: Path):
    catalog_path = tmp_path / "questions.jsonl"
    catalog_path.write_text(
        '{"id":"drb_069","source":"DeepResearch Bench","topic":"Software Development","language":"en","query":"A2A vs MCP"}\n',
        encoding="utf-8",
    )

    question, metadata = MODULE.resolve_question(
        question_text="Direct override question",
        question_id="drb_069",
        question_catalog=str(catalog_path),
    )

    assert question == "Direct override question"
    assert metadata["source"] == "direct_input"
    assert metadata["id"] is None
