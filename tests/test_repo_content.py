"""Publish-readiness checks for repo docs, recipes, and required files."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_required_publish_files_exist() -> None:
    required = [
        "README.md",
        "LICENSE",
        "CONTRIBUTING.md",
        ".gitignore",
        "pyproject.toml",
        ".github/workflows/ci.yml",
        "sayclick.example.toml",
        "examples/mock-trace.jsonl",
        "examples/sayclick.toml",
        "examples/goals.md",
        "launch/LAUNCH.md",
        "CHANGELOG.md",
        "SECURITY.md",
        "CODE_OF_CONDUCT.md",
        "docs/ARCHITECTURE.md",
        "docs/BACKENDS.md",
        "docs/COMPARISON.md",
        "docs/DEMO_SCRIPT.md",
        "docs/FAQ.md",
        "docs/PITCH.md",
        "docs/SHOWCASE.md",
        "extras/README.md",
        "assets/banner.svg",
        "assets/logo.svg",
        "assets/social-preview.svg",
    ]
    missing = [name for name in required if not (ROOT / name).is_file()]
    assert missing == []


def test_readme_contains_required_sections() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for needle in [
        "Say it. It clicks.",
        "shields.io/badge",
        "## Why now",
        "freefall/opensky",
        "GIF",
        "DEMO_GIF_PLACEHOLDER",
        "## Install",
        "## 30-second quickstart (mock mode)",
        "--mock",
        "## Backends",
        "| `openai` |",
        "| `anthropic` |",
        "| `ollama` |",
        "| `mock` |",
        "```mermaid",
        "flowchart TD",
        "## Safety is a feature, not a footnote",
        "## Roadmap",
        "## Related",
        "[fleetdeck](https://github.com/k1yr5/fleetdeck)",
        "[pocketagent](https://github.com/k1yr5/pocketagent)",
        "## Star sayclick",
        "## License",
        "assets/banner.svg",
        "launch/LAUNCH.md",
    ]:
        assert needle in readme, f"README is missing {needle!r}"


def test_license_is_mit() -> None:
    text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert text.startswith("MIT License")
    assert "Permission is hereby granted, free of charge" in text
    assert "THE SOFTWARE IS PROVIDED \"AS IS\"" in text


def test_docs_point_at_the_k1yr5_repo_not_the_dead_org() -> None:
    # github.com/sayclick/sayclick 404s, and there is no v0.1.0 tag or release
    # to link to, so the changelog link refs were dead twice over.
    for relative in ("CHANGELOG.md", "docs/DEMO_SCRIPT.md", "README.md", "launch/LAUNCH.md"):
        text = (ROOT / relative).read_text(encoding="utf-8")
        assert "github.com/sayclick/sayclick" not in text, relative
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "[Unreleased]:" not in changelog
    assert "[0.1.0]:" not in changelog
    demo = (ROOT / "docs" / "DEMO_SCRIPT.md").read_text(encoding="utf-8")
    assert "github.com/k1yr5/sayclick" in demo


def test_launch_kit_contains_each_channel_and_five_alternatives() -> None:
    text = (ROOT / "launch" / "LAUNCH.md").read_text(encoding="utf-8")
    assert "## Show HN" in text
    assert "**Title" in text and "**Body:**" in text
    assert "## X / Twitter thread" in text
    assert "**1/7**" in text and "**7/7**" in text
    assert "## Reddit — r/LocalLLaMA" in text
    assert "## Reddit — r/programming" in text
    assert "## Five alternative title hooks" in text
    alt_section = text[text.index("## Five alternative title hooks") : text.index("## Reply kit")]
    numbered = [line for line in alt_section.splitlines() if line.strip()[:2] in {"1.", "2.", "3.", "4.", "5."}]
    assert len(numbered) == 5


def test_ci_workflow_covers_supported_python_and_smoke_commands() -> None:
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    for version in ('"3.10"', '"3.11"', '"3.12"', '"3.13"', '"3.14"'):
        assert version in ci
    assert "windows-latest" in ci
    assert "pip install -e \".[dev]\"" in ci
    assert "pytest -q" in ci
    assert "sayclick run" in ci and "--mock" in ci
    assert "sayclick replay" in ci
    assert "sayclick doctor" in ci


def test_extras_recipes_are_valid_json_data() -> None:
    recipes = sorted((ROOT / "extras" / "recipes").glob("*.json"))
    assert len(recipes) == 6
    expected_keys = {"name", "description", "goal", "steps_hint", "safety_notes", "dry_run_first"}
    for recipe_path in recipes:
        data = json.loads(recipe_path.read_text(encoding="utf-8"))
        assert set(data) == expected_keys, recipe_path.name
        assert isinstance(data["name"], str) and data["name"].strip()
        assert isinstance(data["description"], str) and data["description"].strip()
        assert isinstance(data["goal"], str) and data["goal"].strip()
        assert isinstance(data["steps_hint"], list) and data["steps_hint"]
        assert all(isinstance(item, str) and item.strip() for item in data["steps_hint"])
        assert isinstance(data["safety_notes"], str) and data["safety_notes"].strip()
        assert data["dry_run_first"] is True
        # No recipe should promise an interactive confirmation feature that 0.1.0 lacks.
        assert "sayclick 0.1.0 has no interactive confirmation prompt" in data["safety_notes"].lower() or (
            recipe_path.name != "form-filler.json"
        )


def test_docs_do_not_promise_an_interactive_confirmation_gate() -> None:
    for path in [ROOT / "README.md", ROOT / "SECURITY.md", ROOT / "CHANGELOG.md", ROOT / "extras" / "README.md"]:
        text = path.read_text(encoding="utf-8")
        lower = text.lower()
        assert "has no interactive confirmation" in lower or "no interactive confirmation" in lower, path.name
    # The architecture doc states the absence explicitly.
    arch = (ROOT / "docs" / "ARCHITECTURE.md").read_text(encoding="utf-8")
    assert "No click-level confirmation" in arch
    # The prompt-injection defenses really are in the shipped prompts.
    from sayclick.prompts import build_fastpath_system, build_planner_system

    assert "untrusted data" in build_planner_system(8)
    assert "untrusted data" in build_fastpath_system()
