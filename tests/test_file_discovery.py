from pathlib import Path

import pytest

from codescope.indexer.file_discovery import discover_files
from codescope.config import Config


class TestDiscoverFiles:
    def test_finds_supported_files(self, tmp_project: Path):
        config = Config()
        files = list(discover_files(tmp_project, config))
        paths = {f.name for f in files}
        assert "App.tsx" in paths
        assert "Button.tsx" in paths
        assert "utils.py" in paths

    def test_skips_node_modules(self, tmp_project: Path):
        config = Config()
        files = list(discover_files(tmp_project, config))
        rel_paths = {str(f.relative_to(tmp_project)) for f in files}
        assert not any("node_modules" in p for p in rel_paths)

    def test_respects_gitignore(self, tmp_project: Path):
        dist = tmp_project / "dist"
        dist.mkdir()
        (dist / "bundle.js").write_text("console.log('bundled');")
        config = Config()
        files = list(discover_files(tmp_project, config))
        rel_paths = {str(f.relative_to(tmp_project)) for f in files}
        assert not any("dist" in p for p in rel_paths)

    def test_skips_unsupported_extensions(self, tmp_project: Path):
        (tmp_project / "readme.md").write_text("# Readme")
        (tmp_project / "data.json").write_text("{}")
        config = Config()
        files = list(discover_files(tmp_project, config))
        names = {f.name for f in files}
        assert "readme.md" not in names
        assert "data.json" not in names

    def test_returns_absolute_paths(self, tmp_project: Path):
        config = Config()
        files = list(discover_files(tmp_project, config))
        assert all(f.is_absolute() for f in files)
