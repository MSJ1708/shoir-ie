"""V11D-G6 and V11E-H12: the project's skills and specialist role files are well formed.

Claude Code finds a skill only at ``.claude/skills/<name>/SKILL.md`` and a role only at ``.claude/agents/<name>.md``, and
only when the file starts with a front-matter block that names it. A file with a missing or misspelt block is silently
not found, so the check is on that block. It does not test what a skill or a role says.

H12 asks that the 18 v7 roles stay authoritative. Overlays 19 to 24 are not agent files and are not claimed here.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n", re.S)


def front_matter(path: Path) -> dict[str, str]:
    """The ``key: value`` lines of the block at the top of ``path``; empty when there is no block."""
    match = FRONT_MATTER.match(path.read_text(encoding="utf-8"))
    if not match:
        return {}
    pairs = (line.split(":", 1) for line in match.group(1).splitlines() if ":" in line and not line.startswith(" "))
    return {key.strip(): value.strip().strip('"') for key, value in pairs}


def role_problems(root: Path) -> list[str]:
    files = sorted((root / ".claude" / "agents").glob("*.md"))
    problems = []
    numbers = [m.group(1) for f in files if (m := re.fullmatch(r"shoir-(\d\d)-[a-z0-9-]+\.md", f.name))]
    if numbers != [f"{n:02d}" for n in range(1, 19)]:
        problems.append(f"the 18 roles are not numbered 01 to 18 without a gap: {numbers}")
    for file in files:
        meta = front_matter(file)
        if meta.get("name") != file.stem:
            problems.append(f"{file.name}: name is {meta.get('name')!r}, not the file name")
        if not meta.get("description"):
            problems.append(f"{file.name}: no description")
        if not meta.get("tools"):
            problems.append(f"{file.name}: no tools line")
    return problems


def skill_problems(root: Path) -> list[str]:
    folders = sorted(p for p in (root / ".claude" / "skills").iterdir() if p.is_dir())
    problems = []
    if "shoir-ie-continue" not in [p.name for p in folders]:
        problems.append("the project skill shoir-ie-continue (G6) is missing")
    for folder in folders:
        skill = folder / "SKILL.md"
        if not skill.is_file():
            problems.append(f"{folder.name}: no SKILL.md")
            continue
        meta = front_matter(skill)
        if meta.get("name") != folder.name:
            problems.append(f"{folder.name}: name is {meta.get('name')!r}, not the folder name")
        if not meta.get("description"):
            problems.append(f"{folder.name}: no description")
    return problems


def test_the_eighteen_roles_are_found_by_name():
    assert role_problems(ROOT) == []


def test_every_skill_has_a_named_skill_file_and_the_continue_skill_exists():
    assert skill_problems(ROOT) == []


def _copy_tree(tmp_path: Path) -> Path:
    for kind in ("agents", "skills"):
        for source in (ROOT / ".claude" / kind).rglob("*.md"):
            target = tmp_path / source.relative_to(ROOT)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    return tmp_path


def test_a_role_with_a_wrong_name_a_missing_block_or_a_gap_is_reported(tmp_path):
    root = _copy_tree(tmp_path)
    agents = root / ".claude" / "agents"
    text = (agents / "shoir-13-independent-qa.md").read_text(encoding="utf-8")
    (agents / "shoir-13-independent-qa.md").write_text(text.replace("name: shoir-13-independent-qa", "name: independent-qa"), encoding="utf-8")
    (agents / "shoir-14-performance-reliability.md").write_text("no front matter here\n", encoding="utf-8")
    (agents / "shoir-18-product-readiness.md").unlink()
    assert role_problems(root) == [
        f"the 18 roles are not numbered 01 to 18 without a gap: {[f'{n:02d}' for n in range(1, 18)]}",
        "shoir-13-independent-qa.md: name is 'independent-qa', not the file name",
        "shoir-14-performance-reliability.md: name is None, not the file name",
        "shoir-14-performance-reliability.md: no description",
        "shoir-14-performance-reliability.md: no tools line",
    ]


def test_a_skill_without_its_file_or_its_name_is_reported(tmp_path):
    root = _copy_tree(tmp_path)
    skills = root / ".claude" / "skills"
    (skills / "shoir-ie-continue" / "SKILL.md").unlink()
    text = (skills / "shoir-app-check" / "SKILL.md").read_text(encoding="utf-8")
    (skills / "shoir-app-check" / "SKILL.md").write_text(text.replace("name: shoir-app-check", "name: app-check", 1), encoding="utf-8")
    assert skill_problems(root) == [
        "shoir-app-check: name is 'app-check', not the folder name",
        "shoir-ie-continue: no SKILL.md",
    ]
