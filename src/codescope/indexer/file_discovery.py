from pathlib import Path
from typing import Iterator

from pathspec import PathSpec

from codescope.config import Config


def _load_gitignore(root: Path) -> PathSpec | None:
    gitignore_path = root / ".gitignore"
    if gitignore_path.exists():
        with open(gitignore_path) as f:
            return PathSpec.from_lines("gitignore", f)
    return None


def discover_files(root: Path, config: Config) -> Iterator[Path]:
    """Walk a directory tree and yield supported source files.

    Respects .gitignore and skips configured directories.
    """
    root = root.resolve()
    gitignore = _load_gitignore(root)

    for path in root.rglob("*"):
        if not path.is_file():
            continue

        rel = path.relative_to(root)
        if any(part in config.skip_dirs for part in rel.parts):
            continue

        if path.suffix not in config.supported_extensions:
            continue

        if gitignore and gitignore.match_file(str(rel)):
            continue

        yield path
