import struct
from pathlib import Path

import pytest

from codescope.storage.database import Database


class TestDatabaseSchema:
    def test_creates_tables_on_init(self, db_path: Path):
        db = Database(db_path)
        tables = db.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall()
        table_names = {row[0] for row in tables}
        assert "files" in table_names
        assert "symbols" in table_names
        assert "chunks" in table_names
        assert "dependencies" in table_names

    def test_creates_fts_tables(self, db_path: Path):
        db = Database(db_path)
        tables = db.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall()
        table_names = {row[0] for row in tables}
        assert "chunks_fts" in table_names
        assert "symbols_fts" in table_names


class TestFileOperations:
    def test_insert_file(self, db_path: Path):
        db = Database(db_path)
        file_id = db.insert_file("src/App.tsx", "typescript", 1234567890.0, "Main app component")
        assert file_id == 1

    def test_insert_file_returns_existing_on_duplicate(self, db_path: Path):
        db = Database(db_path)
        id1 = db.insert_file("src/App.tsx", "typescript", 1234567890.0, "Main app")
        id2 = db.insert_file("src/App.tsx", "typescript", 1234567890.0, "Main app")
        assert id1 == id2

    def test_get_file_by_path(self, db_path: Path):
        db = Database(db_path)
        db.insert_file("src/App.tsx", "typescript", 1234567890.0, "Main app")
        row = db.get_file_by_path("src/App.tsx")
        assert row is not None
        assert row["path"] == "src/App.tsx"
        assert row["language"] == "typescript"


class TestSymbolOperations:
    def test_insert_symbol(self, db_path: Path):
        db = Database(db_path)
        file_id = db.insert_file("src/App.tsx", "typescript", 0.0, "")
        sym_id = db.insert_symbol(
            name="App",
            kind="component",
            file_id=file_id,
            line_start=9,
            line_end=12,
            signature="function App({ title, subtitle }: AppProps)",
            docstring="",
            is_exported=True,
        )
        assert sym_id == 1

    def test_get_exports_for_file(self, db_path: Path):
        db = Database(db_path)
        file_id = db.insert_file("src/App.tsx", "typescript", 0.0, "")
        db.insert_symbol("App", "component", file_id, 9, 12, "function App()", "", True)
        db.insert_symbol("helper", "function", file_id, 1, 3, "function helper()", "", False)
        exports = db.get_exports(file_id)
        assert len(exports) == 1
        assert exports[0]["name"] == "App"


class TestDependencyOperations:
    def test_insert_and_query_dependencies(self, db_path: Path):
        db = Database(db_path)
        f1 = db.insert_file("src/App.tsx", "typescript", 0.0, "")
        f2 = db.insert_file("src/Button.tsx", "typescript", 0.0, "")
        db.insert_dependency(f1, f2, "Button")
        imports = db.get_imports(f1)
        assert len(imports) == 1
        assert imports[0]["path"] == "src/Button.tsx"
        assert imports[0]["import_specifier"] == "Button"

    def test_get_importers(self, db_path: Path):
        db = Database(db_path)
        f1 = db.insert_file("src/App.tsx", "typescript", 0.0, "")
        f2 = db.insert_file("src/Button.tsx", "typescript", 0.0, "")
        db.insert_dependency(f1, f2, "Button")
        importers = db.get_importers(f2)
        assert len(importers) == 1
        assert importers[0]["path"] == "src/App.tsx"


class TestChunkOperations:
    def test_insert_chunk(self, db_path: Path):
        db = Database(db_path)
        file_id = db.insert_file("src/App.tsx", "typescript", 0.0, "")
        sym_id = db.insert_symbol("App", "component", file_id, 1, 10, "", "", True)
        embedding = [0.1] * 1536
        chunk_id = db.insert_chunk("function App() {}", embedding, file_id, sym_id, 1, 10)
        assert chunk_id == 1

    def test_vector_search(self, db_path: Path):
        db = Database(db_path)
        f1 = db.insert_file("src/App.tsx", "typescript", 0.0, "App component")
        s1 = db.insert_symbol("App", "component", f1, 1, 10, "", "", True)
        emb_a = [1.0] + [0.0] * 1535
        emb_b = [0.0] * 1536
        db.insert_chunk("function App() {}", emb_a, f1, s1, 1, 10)
        f2 = db.insert_file("src/Other.tsx", "typescript", 0.0, "Other")
        s2 = db.insert_symbol("Other", "component", f2, 1, 5, "", "", True)
        db.insert_chunk("function Other() {}", emb_b, f2, s2, 1, 5)
        query = [0.9] + [0.0] * 1535
        results = db.vector_search(query, limit=2)
        assert len(results) >= 1
        assert results[0]["file_path"] == "src/App.tsx"


class TestFTSSearch:
    def test_keyword_search_chunks(self, db_path: Path):
        db = Database(db_path)
        file_id = db.insert_file("src/App.tsx", "typescript", 0.0, "")
        sym_id = db.insert_symbol("App", "component", file_id, 1, 10, "", "", True)
        db.insert_chunk("function App() { return <div>hello</div> }", [0.0] * 1536, file_id, sym_id, 1, 10)
        results = db.keyword_search("App", limit=5)
        assert len(results) >= 1


class TestClearAndSummary:
    def test_clear_all(self, db_path: Path):
        db = Database(db_path)
        db.insert_file("src/App.tsx", "typescript", 0.0, "")
        db.clear_all()
        row = db.get_file_by_path("src/App.tsx")
        assert row is None

    def test_get_summary(self, db_path: Path):
        db = Database(db_path)
        db.insert_file("src/App.tsx", "typescript", 0.0, "")
        db.insert_file("src/utils.py", "python", 0.0, "")
        summary = db.get_summary()
        assert summary["total_files"] == 2
        assert summary["languages"]["typescript"] == 1
        assert summary["languages"]["python"] == 1
