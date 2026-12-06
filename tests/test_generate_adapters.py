"""Tests for scripts/generate_adapters.py."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

import scripts.generate_adapters as generate_adapters
import scripts.package_types as package_types
from scripts.frontmatter import parse_frontmatter
from scripts.generate_adapters import (
    CodexAdapter,
    GeminiAdapter,
    load_packages,
    main,
)


def _write_skill(skills_dir: Path, name: str) -> None:
    package_dir = skills_dir / name
    package_dir.mkdir(parents=True)
    (package_dir / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: Test skill {name}.\n---\n\n# {name}\n",
        encoding="utf-8",
    )


def _write_stale(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("stale", encoding="utf-8")


@pytest.fixture
def repo_with_archived_skill(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Repo layout with one active skill and one archived skill."""
    repo = tmp_path / "repo"
    _write_skill(repo / "skills", "kept")
    _write_skill(repo / "archive" / "skills", "retired")
    monkeypatch.setattr(package_types, "REPO_ROOT", repo)
    monkeypatch.setattr(generate_adapters, "REPO_ROOT", repo)
    return repo


def test_invalid_definition_leaves_existing_generation_untouched(
    repo_with_archived_skill: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    invalid = repo_with_archived_skill / "skills" / "bad"
    invalid.mkdir()
    (invalid / "SKILL.md").write_text("---\n- not-a-mapping\n---\nBody.\n")
    out = tmp_path / "out"
    retained = out / "cursor" / ".cursor" / "rules" / "kept.mdc"
    _write_stale(retained)
    monkeypatch.setattr(sys, "argv", ["generate_adapters.py", "--output-dir", str(out)])

    assert main() == 1
    assert {
        p.relative_to(out).as_posix(): p.read_text()
        for p in out.rglob("*")
        if p.is_file()
    } == {"cursor/.cursor/rules/kept.mdc": "stale"}


def test_skill_licenses_survive_all_adapter_distributions(
    repo_with_archived_skill: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    package = repo_with_archived_skill / "skills" / "kept"
    license_bytes = b"Original license terms\r\nSecond line\r\n"
    notice_bytes = b"Original attribution notice\n"
    (package / "LICENSE-MIT").write_bytes(license_bytes)
    (package / "NOTICE.txt").write_bytes(notice_bytes)
    out = tmp_path / "out"
    monkeypatch.setattr(sys, "argv", ["generate_adapters.py", "--output-dir", str(out)])

    assert main() == 0

    locations = (
        out / "cursor" / ".cursor" / "licenses" / "kept",
        out / "codex" / "skills" / "licenses" / "kept",
        out / "gemini" / ".gemini" / "skills" / "kept",
    )
    for location in locations:
        assert (location / "LICENSE-MIT").read_bytes() == license_bytes
        assert (location / "NOTICE.txt").read_bytes() == notice_bytes
        (location / "LICENSE-local").write_text("local")
        (location / "NOTICE.txt").write_text("locally edited")

    (package / "LICENSE-MIT").rename(package / "LICENSE.md")
    (package / "NOTICE.txt").unlink()
    assert main() == 0
    for location in locations:
        assert not (location / "LICENSE-MIT").exists()
        assert (location / "LICENSE.md").read_bytes() == license_bytes
        assert (location / "LICENSE-local").read_text() == "local"
        assert (location / "NOTICE.txt").read_text() == "locally edited"


def test_cursor_serializes_description_and_globs_as_yaml(
    repo_with_archived_skill: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    definition = repo_with_archived_skill / "skills" / "kept" / "SKILL.md"
    description = "Use when requesting operations: review and verification."
    definition.write_text(
        f'---\nname: kept\ndescription: "{description}"\n'
        "metadata:\n  language_targets: [python]\n---\n# Test\n"
    )
    out = tmp_path / "out"
    monkeypatch.setattr(
        sys, "argv", ["generate_adapters.py", "--output-dir", str(out), "--validate"]
    )
    assert main() == 0
    assert parse_frontmatter(
        (out / "cursor" / ".cursor" / "rules" / "kept.mdc").read_text()
    ) == {
        "description": description,
        "globs": "**/*.py",
        "alwaysApply": False,
    }


def test_active_skill_with_archived_namesake_keeps_its_notices(
    repo_with_archived_skill: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _write_skill(repo_with_archived_skill / "skills", "retired")
    (repo_with_archived_skill / "skills" / "retired" / "LICENSE").write_text("current")
    out = tmp_path / "out"
    monkeypatch.setattr(sys, "argv", ["generate_adapters.py", "--output-dir", str(out)])
    assert main() == 0
    for location in (
        out / "cursor" / ".cursor" / "licenses" / "retired",
        out / "codex" / "skills" / "licenses" / "retired",
        out / "gemini" / ".gemini" / "skills" / "retired",
    ):
        assert (location / "LICENSE").read_text() == "current"


class TestStaleOutputPruning:
    def test_archived_skill_is_not_discovered(
        self, repo_with_archived_skill: Path
    ) -> None:
        names = {pkg.name for pkg in load_packages()["skill"]}

        assert names == {"kept"}

    def test_regeneration_removes_output_of_archived_skill(
        self,
        repo_with_archived_skill: Path,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        out = tmp_path / "out"
        # Generate actual owned notices before moving the skill into the archive.
        archived = repo_with_archived_skill / "archive" / "skills" / "retired"
        active = repo_with_archived_skill / "skills" / "retired"
        archived.rename(active)
        (active / "LICENSE").write_text("original")
        monkeypatch.setattr(
            sys, "argv", ["generate_adapters.py", "--output-dir", str(out)]
        )
        assert main() == 0
        active.rename(archived)
        for directory in (
            out / "cursor" / ".cursor" / "licenses" / "retired",
            out / "codex" / "skills" / "licenses" / "retired",
        ):
            (directory / "notes.txt").write_text("local")
            (directory / "LICENSE-local").write_text("local license")
        _write_stale(out / "gemini" / ".gemini" / "skills" / "retired" / "SKILL.md")
        _write_stale(
            out / "gemini" / ".gemini" / "skills" / "retired" / "references" / "r.md"
        )
        # Files the generator does not own must survive.
        _write_stale(out / "cursor" / ".cursor" / "rules" / "notes.txt")
        _write_stale(out / "cursor" / ".cursor" / "licenses" / "local" / "LICENSE")
        _write_stale(out / "codex" / "skills" / "licenses" / "local" / "LICENSE")
        _write_stale(out / "cursor" / ".cursor" / "rules" / "local.mdc")
        _write_stale(out / "gemini" / ".gemini" / "skills" / "local" / "SKILL.md")
        _write_stale(out / "gemini" / ".gemini" / "settings.json")
        monkeypatch.setattr(
            sys, "argv", ["generate_adapters.py", "--output-dir", str(out)]
        )

        assert main() == 0

        assert (out / "cursor" / ".cursor" / "rules" / "kept.mdc").is_file()
        assert (out / "gemini" / ".gemini" / "skills" / "kept" / "SKILL.md").is_file()
        assert not (out / "cursor" / ".cursor" / "rules" / "retired.mdc").exists()
        for directory in (
            out / "cursor" / ".cursor" / "licenses" / "retired",
            out / "codex" / "skills" / "licenses" / "retired",
        ):
            assert not (directory / "LICENSE").exists()
            assert (directory / "notes.txt").read_text() == "local"
            assert (directory / "LICENSE-local").read_text() == "local license"
        assert not (out / "gemini" / ".gemini" / "skills" / "retired").exists()
        assert (out / "cursor" / ".cursor" / "rules" / "notes.txt").is_file()
        assert (
            out / "cursor" / ".cursor" / "licenses" / "local" / "LICENSE"
        ).read_text() == "stale"
        assert (
            out / "codex" / "skills" / "licenses" / "local" / "LICENSE"
        ).read_text() == "stale"
        assert (
            out / "cursor" / ".cursor" / "rules" / "local.mdc"
        ).read_text() == "stale"
        assert (
            out / "gemini" / ".gemini" / "skills" / "local" / "SKILL.md"
        ).read_text() == "stale"
        assert (out / "gemini" / ".gemini" / "settings.json").is_file()
        assert (
            "retired"
            not in (out / "codex" / "skills" / "AGENTS.md")
            .read_text(encoding="utf-8")
            .lower()
        )

    def test_partial_generation_keeps_output_of_unrequested_types(
        self,
        repo_with_archived_skill: Path,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        out = tmp_path / "out"
        _write_stale(out / "cursor" / ".cursor" / "rules" / "existing-agent.mdc")
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "generate_adapters.py",
                "--output-dir",
                str(out),
                "--platform",
                "cursor",
                "--type",
                "skill",
            ],
        )

        assert main() == 0

        assert (out / "cursor" / ".cursor" / "rules" / "kept.mdc").is_file()
        assert (out / "cursor" / ".cursor" / "rules" / "existing-agent.mdc").is_file()


class TestCodexAdapter:
    def test_generated_root_stays_within_size_budget(self, tmp_path: Path) -> None:
        output_dir = tmp_path / "adapters" / "codex"
        adapter = CodexAdapter(output_dir)

        adapter.generate(load_packages())

        root = output_dir / "AGENTS.md"
        assert root.exists()
        assert len(root.read_bytes()) <= adapter.SIZE_BUDGET_BYTES
        assert adapter.validate() == []


class TestGeminiAdapter:
    def test_same_name_utility_wrapper_replaces_skill(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        repo = tmp_path / "repo"
        _write_skill(repo / "skills", "shared")
        for subdir, filename in (("scripts", "launcher.sh"), ("references", "a.md")):
            (repo / "skills" / "shared" / subdir).mkdir()
            (repo / "skills" / "shared" / subdir / filename).write_text(
                "skill-only\n", encoding="utf-8"
            )
        _write_skill(repo / "skills", "plain")
        utility = repo / "utilities" / "shared"
        (utility / "scripts").mkdir(parents=True)
        (utility / "UTILITY.md").write_text(
            "---\nname: shared\ndescription: Test utility shared.\n"
            "utility: {runtime: python, entry_point: scripts/run.py}\n---\n\n"
            "# Utility body\n",
            encoding="utf-8",
        )
        (utility / "scripts" / "run.py").write_text("print()\n", encoding="utf-8")
        monkeypatch.setattr(package_types, "REPO_ROOT", repo)
        monkeypatch.setattr(generate_adapters, "REPO_ROOT", repo)
        output_dir = tmp_path / "gemini"

        GeminiAdapter(output_dir).generate(load_packages())

        skills = output_dir / ".gemini" / "skills"
        assert (skills / "plain" / "SKILL.md").is_file()
        assert "# Utility body" in (skills / "shared" / "SKILL.md").read_text(
            encoding="utf-8"
        )
        assert sorted(p.name for p in (skills / "shared").iterdir()) == [
            "SKILL.md",
            "scripts",
        ]
        assert sorted(p.name for p in (skills / "shared" / "scripts").iterdir()) == [
            "run.py"
        ]


def test_prompt_adapters_skip_native_extensions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Executable native modules are never rewritten into prompt artifacts."""
    repo = tmp_path / "repo"
    _write_skill(repo / "skills", "plain")
    native = repo / "extensions" / "native-demo"
    (native / "omp").mkdir(parents=True)
    (native / "EXTENSION.md").write_text(
        "---\nname: native-demo\ndescription: Native demo extension.\n"
        "extension: {schema_version: 1}\n---\n\n# Native demo body\n",
        encoding="utf-8",
    )
    (native / "omp" / "index.ts").write_text(
        'export default function (pi) { pi.registerCommand("armory-native-demo", {}); }\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(package_types, "REPO_ROOT", repo)
    monkeypatch.setattr(generate_adapters, "REPO_ROOT", repo)
    packages = load_packages()
    assert [pkg.name for pkg in packages["extension"]] == ["native-demo"]

    for name, adapter_cls in generate_adapters._ADAPTERS.items():
        output_dir = tmp_path / name
        adapter_cls(output_dir).generate(packages)
        generated = [path for path in output_dir.rglob("*") if path.is_file()]
        assert generated, name
        for path in generated:
            assert "native-demo" not in path.as_posix()
            text = path.read_text(encoding="utf-8")
            assert "Native demo body" not in text
            assert "registerCommand" not in text
        assert f"{name}: skipped 1" in capsys.readouterr().err
