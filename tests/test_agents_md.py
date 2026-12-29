from pathlib import Path


def test_agents_md_contains_architecture_rules() -> None:
    content = Path("AGENTS.md").read_text(encoding="utf-8")

    assert "## Architecture And Maintainability Rules" in content
    assert "Keep orchestration thin" in content
    assert "Do not add new Agent capability by appending more branches" in content
    assert "Avoid `dict`, `list[dict]`, `Record<string, unknown>`" in content
    assert "Any file approaching 400 lines" in content
