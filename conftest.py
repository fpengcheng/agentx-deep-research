"""Pytest configuration shared by repository-level test runs."""

LEGACY_TEST_OPTIONS = (
    ("--research-agent", "Agent type: multi_agent or graph"),
    ("--search-api", "Search API to use"),
    ("--eval-model", "Model for evaluation"),
    ("--supervisor-model", "Model for supervisor agent"),
    ("--researcher-model", "Model for researcher agent"),
    ("--planner-provider", "Provider for planner model"),
    ("--planner-model", "Model for planning"),
    ("--writer-provider", "Provider for writer model"),
    ("--writer-model", "Model for writing"),
    ("--max-search-depth", "Maximum search depth"),
)


def pytest_addoption(parser):
    """Add command-line options used by legacy integration tests."""
    for option, help_text in LEGACY_TEST_OPTIONS:
        try:
            parser.addoption(option, action="store", help=help_text)
        except ValueError as exc:
            if "already added" not in str(exc):
                raise
