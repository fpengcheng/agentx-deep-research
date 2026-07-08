from open_deep_research.configuration import Configuration


def test_runnable_config_overrides_env_search_provider_chain(monkeypatch):
    monkeypatch.setenv("SEARCH_PROVIDER_CHAIN", "duckduckgo")

    configuration = Configuration.from_runnable_config(
        {"configurable": {"search_provider_chain": ["local_mock"]}}
    )

    assert configuration.search_provider_chain == ["local_mock"]


def test_env_used_for_search_provider_chain_when_config_missing(monkeypatch):
    monkeypatch.setenv("SEARCH_PROVIDER_CHAIN", "tavily,duckduckgo")

    configuration = Configuration.from_runnable_config({"configurable": {}})

    assert configuration.search_provider_chain == ["tavily", "duckduckgo"]


def test_default_search_provider_chain_when_config_and_env_missing(monkeypatch):
    monkeypatch.delenv("SEARCH_PROVIDER_CHAIN", raising=False)

    configuration = Configuration.from_runnable_config({"configurable": {}})

    assert configuration.search_provider_chain == ["serper", "tavily", "duckduckgo"]
    assert configuration.retrieval_ranking_profile == "hybrid_with_reranker"


def test_red_blue_mode_defaults_to_standard(monkeypatch):
    monkeypatch.delenv("RED_BLUE_MODE", raising=False)

    configuration = Configuration.from_runnable_config({"configurable": {}})

    assert configuration.red_blue_mode == "standard"


def test_runnable_config_overrides_env_bool(monkeypatch):
    monkeypatch.setenv("ENABLE_DAG_RESEARCH_PLANNING", "false")

    configuration = Configuration.from_runnable_config(
        {"configurable": {"enable_dag_research_planning": True}}
    )

    assert configuration.enable_dag_research_planning is True


def test_runnable_config_overrides_env_coverage_planner_bool(monkeypatch):
    monkeypatch.setenv("ENABLE_COVERAGE_PLANNER", "false")

    configuration = Configuration.from_runnable_config(
        {"configurable": {"enable_coverage_planner": True}}
    )

    assert configuration.enable_coverage_planner is True


def test_runnable_config_overrides_env_retrieval_broker_bool(monkeypatch):
    monkeypatch.setenv("ENABLE_RETRIEVAL_BROKER", "false")

    configuration = Configuration.from_runnable_config(
        {"configurable": {"enable_retrieval_broker": True}}
    )

    assert configuration.enable_retrieval_broker is True


def test_runnable_config_overrides_env_retrieval_source_families(monkeypatch):
    monkeypatch.setenv("RETRIEVAL_SOURCE_FAMILIES", "web,memory")

    configuration = Configuration.from_runnable_config(
        {"configurable": {"retrieval_source_families": ["web"]}}
    )

    assert configuration.retrieval_source_families == ["web"]


def test_runnable_config_overrides_env_memory_recall_bool(monkeypatch):
    monkeypatch.setenv("ENABLE_MEMORY_RECALL", "false")

    configuration = Configuration.from_runnable_config(
        {"configurable": {"enable_memory_recall": True}}
    )

    assert configuration.enable_memory_recall is True


def test_runnable_config_overrides_env_gap_repair_bool(monkeypatch):
    monkeypatch.setenv("ENABLE_GAP_REPAIR", "false")

    configuration = Configuration.from_runnable_config(
        {"configurable": {"enable_gap_repair": True}}
    )

    assert configuration.enable_gap_repair is True


def test_runnable_config_overrides_env_coverage_writer_bool(monkeypatch):
    monkeypatch.setenv("ENABLE_COVERAGE_AWARE_WRITER", "false")

    configuration = Configuration.from_runnable_config(
        {"configurable": {"enable_coverage_aware_writer": True}}
    )

    assert configuration.enable_coverage_aware_writer is True


def test_runnable_config_overrides_env_provider_reliability_bool(monkeypatch):
    monkeypatch.setenv("ENABLE_PROVIDER_RELIABILITY_POLICY", "false")

    configuration = Configuration.from_runnable_config(
        {"configurable": {"enable_provider_reliability_policy": True}}
    )

    assert configuration.enable_provider_reliability_policy is True


def test_runnable_config_overrides_env_run_manifest_bool(monkeypatch):
    monkeypatch.setenv("ENABLE_RUN_MANIFEST", "false")

    configuration = Configuration.from_runnable_config(
        {"configurable": {"enable_run_manifest": True}}
    )

    assert configuration.enable_run_manifest is True


def test_runnable_config_overrides_env_dynamic_dag_bool(monkeypatch):
    monkeypatch.setenv("ENABLE_DYNAMIC_RESEARCH_DAG", "false")

    configuration = Configuration.from_runnable_config(
        {"configurable": {"enable_dynamic_research_dag": True}}
    )

    assert configuration.enable_dynamic_research_dag is True


def test_runnable_config_overrides_env_dynamic_dag_budget(monkeypatch):
    monkeypatch.setenv("MAX_DYNAMIC_REVISIONS", "1")

    configuration = Configuration.from_runnable_config(
        {
            "configurable": {
                "max_dynamic_revisions": 4,
                "max_total_dynamic_tasks": 7,
                "min_coverage_improvement": 0.25,
            }
        }
    )

    assert configuration.max_dynamic_revisions == 4
    assert configuration.max_total_dynamic_tasks == 7
    assert configuration.min_coverage_improvement == 0.25


def test_runnable_config_overrides_env_insight_layer(monkeypatch):
    monkeypatch.setenv("ENABLE_INSIGHT_LAYER", "false")
    monkeypatch.setenv("ENABLE_INSIGHT_PREFLIGHT", "false")

    configuration = Configuration.from_runnable_config(
        {
            "configurable": {
                "enable_insight_layer": True,
                "enable_insight_preflight": True,
                "max_insight_cards": 6,
            }
        }
    )

    assert configuration.enable_insight_layer is True
    assert configuration.enable_insight_preflight is True
    assert configuration.max_insight_cards == 6


def test_alias_evidence_db_path_is_respected(monkeypatch, tmp_path):
    monkeypatch.setenv("EVIDENCE_DB_PATH", str(tmp_path / "env.db"))

    configuration = Configuration.from_runnable_config(
        {"configurable": {"evidence_db_path": str(tmp_path / "config.db")}}
    )

    assert configuration.evidence_store_path == str(tmp_path / "config.db")


def test_runnable_config_overrides_env_embedding_provider(monkeypatch):
    monkeypatch.setenv("EMBEDDING_PROVIDER", "mock")
    monkeypatch.setenv("EMBEDDING_MODEL", "env-model")

    configuration = Configuration.from_runnable_config(
        {
            "configurable": {
                "embedding_provider": "openai_compatible",
                "embedding_model": "text-embedding-v4",
            }
        }
    )

    assert configuration.embedding_provider == "openai_compatible"
    assert configuration.embedding_model == "text-embedding-v4"


def test_env_used_for_ingestion_reliability_profile_fields(monkeypatch):
    monkeypatch.setenv("FETCH_CONNECT_TIMEOUT_SECONDS", "8")
    monkeypatch.setenv("FETCH_PROXY_URL", "http://127.0.0.1:7897")
    monkeypatch.setenv("FETCH_ENABLE_PROXY_FALLBACK", "true")
    monkeypatch.setenv("MAX_FETCH_URLS_PER_TASK", "4")
    monkeypatch.setenv("MAX_SUCCESSFUL_DOCS_PER_TASK", "3")
    monkeypatch.setenv("TASK_FETCH_BUDGET_SECONDS", "90")
    monkeypatch.setenv("SNIPPET_FALLBACK_ENABLED", "true")
    monkeypatch.setenv("BAD_URL_CACHE_ENABLED", "true")
    monkeypatch.setenv("FETCH_OBSERVABILITY_ENABLED", "true")
    monkeypatch.setenv("SEARCH_PROVIDER_CHAIN", "serper,duckduckgo")

    configuration = Configuration.from_runnable_config({"configurable": {}})

    assert configuration.fetch_connect_timeout_seconds == 8.0
    assert configuration.fetch_proxy_url == "http://127.0.0.1:7897"
    assert configuration.fetch_enable_proxy_fallback is True
    assert configuration.max_fetch_urls_per_task == 4
    assert configuration.max_successful_docs_per_task == 3
    assert configuration.task_fetch_budget_seconds == 90
    assert configuration.snippet_fallback_enabled is True
    assert configuration.bad_url_cache_enabled is True
    assert configuration.fetch_observability_enabled is True
    assert configuration.search_provider_chain == ["serper", "duckduckgo"]
