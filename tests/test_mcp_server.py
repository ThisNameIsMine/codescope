from pathlib import Path
from unittest.mock import patch

import pytest

from codescope.storage.database import Database
from codescope.server.mcp_server import (
    do_search,
    do_lookup,
    do_summary,
    do_analyze_robustness,
)


@pytest.fixture
def populated_db(db_path: Path) -> Database:
    """Create a database with test data."""
    db = Database(db_path)

    f1 = db.insert_file("src/App.tsx", "typescript", 0.0, "Main app component")
    f2 = db.insert_file("src/Button.tsx", "typescript", 0.0, "Button component")
    f3 = db.insert_file("src/utils.py", "python", 0.0, "Utility functions")

    s1 = db.insert_symbol("App", "component", f1, 9, 12,
        "function App({ title, subtitle }: AppProps)", "", True)
    s2 = db.insert_symbol("AppProps", "interface", f1, 4, 7, "", "", False)
    s3 = db.insert_symbol("Button", "component", f2, 6, 8,
        "function Button({ label, onClick }: ButtonProps)", "", True)
    s4 = db.insert_symbol("add", "function", f3, 1, 3,
        "def add(a: int, b: int) -> int", "Add two numbers.", True)

    db.insert_dependency(f1, f2, "Button")

    emb_app = [1.0, 0.0] + [0.0] * 1534
    emb_btn = [0.0, 1.0] + [0.0] * 1534
    emb_util = [0.0, 0.0, 1.0] + [0.0] * 1533

    db.insert_chunk("function App({ title, subtitle }: AppProps) { ... }",
                    emb_app, f1, s1, 9, 12)
    db.insert_chunk("function Button({ label, onClick }: ButtonProps) { ... }",
                    emb_btn, f2, s3, 6, 8)
    db.insert_chunk("def add(a: int, b: int) -> int: ...",
                    emb_util, f3, s4, 1, 3)

    return db


class TestDoSearch:
    def test_returns_results(self, populated_db: Database):
        query_emb = [0.9, 0.1] + [0.0] * 1534
        with patch("codescope.server.mcp_server._embed_query", return_value=query_emb):
            results = do_search("main app component", populated_db, limit=2)
        assert len(results) >= 1
        assert results[0]["file_path"] == "src/App.tsx"

    def test_respects_limit(self, populated_db: Database):
        query_emb = [0.5, 0.5] + [0.0] * 1534
        with patch("codescope.server.mcp_server._embed_query", return_value=query_emb):
            results = do_search("component", populated_db, limit=1)
        assert len(results) == 1


class TestDoLookup:
    def test_lookup_imports(self, populated_db: Database):
        result = do_lookup(populated_db, file="src/App.tsx", query_type="imports")
        assert len(result) == 1
        assert result[0]["path"] == "src/Button.tsx"

    def test_lookup_importers(self, populated_db: Database):
        result = do_lookup(populated_db, file="src/Button.tsx", query_type="importers")
        assert len(result) == 1
        assert result[0]["path"] == "src/App.tsx"

    def test_lookup_exports(self, populated_db: Database):
        result = do_lookup(populated_db, file="src/App.tsx", query_type="exports")
        names = {r["name"] for r in result}
        assert "App" in names

    def test_lookup_signature(self, populated_db: Database):
        result = do_lookup(populated_db, symbol="App", query_type="signature")
        assert len(result) >= 1
        assert "AppProps" in result[0]["signature"]

    def test_lookup_dependencies(self, populated_db: Database):
        result = do_lookup(populated_db, file="src/App.tsx", query_type="dependencies")
        paths = {r["path"] for r in result}
        assert "src/Button.tsx" in paths


class TestDoSummary:
    def test_returns_summary(self, populated_db: Database):
        result = do_summary(populated_db)
        assert result["total_files"] == 3
        assert "typescript" in result["languages"]


class TestDoAnalyzeRobustness:
    def test_finds_optional_params(self, populated_db: Database):
        f1 = populated_db.get_file_by_path("src/App.tsx")
        populated_db.insert_symbol(
            "renderFrame", "function", f1["id"], 20, 25,
            "function renderFrame(data?: SceneData, fallback: string | null)",
            "", True,
        )
        results = do_analyze_robustness(populated_db, path="src/App.tsx")
        assert len(results) >= 1
