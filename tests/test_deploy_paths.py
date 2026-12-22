"""Nothing that goes into the image may be on the Deploy workflow's skip list.

A change to a skipped file starts no deploy. If something the Dockerfile copies
were skipped, a change to it would reach main and silently never be deployed.
"""

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]


def _read(path: str) -> str:
    return (_ROOT / path).read_text(encoding="utf-8")


def _skipped_patterns() -> list[str]:
    text = _read(".github/workflows/deploy.yml")
    block = re.search(r"\n    paths-ignore:\n((?:      - .*\n)+)", text)
    assert block, "deploy.yml has no paths-ignore list"
    entries = [re.fullmatch(r'      - "(.+)"', line) for line in block[1].splitlines()]
    assert all(entries), "should-deploy.sh only reads double-quoted entries"
    return [entry[1] for entry in entries if entry]


def _is_skipped(path: str) -> bool:
    """GitHub's rule for these patterns: `*` stays in one folder, `**` crosses them."""
    for pattern in _skipped_patterns():
        regex = re.escape(pattern).replace(r"\*\*", ".*").replace(r"\*", "[^/]*")
        if re.fullmatch(regex, path):
            return True
    return False


def _copied_into_image() -> set[str]:
    """Sources of every COPY/ADD that reads from the repository."""
    sources: set[str] = set()
    for line in _read("Dockerfile").replace("\\\n", " ").splitlines():
        words = line.split()
        if not words or words[0].upper() not in {"COPY", "ADD"}:
            continue
        if any(word.startswith("--from=") for word in words):  # from another stage
            continue
        paths = [word for word in words[1:] if not word.startswith("--")]
        sources.update(path.removeprefix("./").rstrip("/") for path in paths[:-1])
    return sources


def test_nothing_in_the_image_is_skipped() -> None:
    sources = _copied_into_image()
    assert "app" in sources  # the parsing found something

    for source in sources | {"Dockerfile", ".dockerignore"}:
        path = _ROOT / source
        assert path.exists(), f"this test cannot read the Dockerfile source {source!r}"
        files = path.rglob("*") if path.is_dir() else [path]
        skipped = [
            name for file in files if _is_skipped(name := file.relative_to(_ROOT).as_posix())
        ]
        assert skipped == [], f"copied into the image but never deployed: {skipped[:5]}"


def test_docs_and_tests_do_not_deploy_but_new_folders_do() -> None:
    assert _is_skipped("README.md")
    assert _is_skipped("docs/screenshots/11.png")
    assert _is_skipped("tests/test_health.py")
    assert not _is_skipped("app/payments/postings.py")
    assert not _is_skipped("a_new_service/main.py")
    assert not _is_skipped("app/templates/receipt.md")  # "*.md" is the top folder only


def test_nothing_in_the_dashboard_image_is_skipped() -> None:
    """Its Dockerfile copies the whole folder, so only its notes may be on the skip list."""
    folder = _ROOT / "frontend"
    ignored = {"node_modules", ".next"}
    sources = [folder / name for name in ("Dockerfile", ".dockerignore", "package-lock.json")]
    sources += [path for path in (folder / "src").rglob("*") if path.is_file()]
    assert len(sources) > 10 and not ignored & {part for p in sources for part in p.parts}

    names = [path.relative_to(_ROOT).as_posix() for path in sources]
    assert [name for name in names if _is_skipped(name)] == []
    assert _is_skipped("frontend/DESIGN.md")
