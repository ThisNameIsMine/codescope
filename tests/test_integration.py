from pathlib import Path
from unittest.mock import patch

import pytest

from codescope.config import Config
from codescope.indexer.file_discovery import discover_files
from codescope.indexer.parser import parse_file
from codescope.indexer.chunker import chunk_file
from codescope.storage.database import Database
from codescope.server.mcp_server import do_search, do_lookup, do_summary, do_analyze_robustness


class TestFullPipeline:
    """Test the complete index -> query pipeline with mock embeddings."""

    def _index_project(self, project_path: Path, db: Database, config: Config):
        """Run the indexing pipeline (mirrors cli.py logic)."""
        files = list(discover_files(project_path, config))
        all_chunks = []
        file_id_map = {}
        # Collect imports for second-pass dependency resolution
        pending_imports: list[tuple[Path, int, list]] = []

        for filepath in files:
            language = config.supported_extensions[filepath.suffix]
            rel_path = str(filepath.relative_to(project_path)).replace("\\", "/")
            source = filepath.read_text(encoding="utf-8")
            parse_result = parse_file(source, language)
            summary = parse_result.generate_summary()
            file_id = db.insert_file(rel_path, language, filepath.stat().st_mtime, summary)
            file_id_map[rel_path] = file_id

            symbol_id_map = {}
            for sym in parse_result.symbols:
                sym_id = db.insert_symbol(
                    sym.name, sym.kind, file_id, sym.line_start, sym.line_end,
                    sym.signature, sym.docstring, sym.is_exported,
                )
                symbol_id_map[sym.name] = sym_id

            chunks = chunk_file(source, language)
            for chunk in chunks:
                sym_id = symbol_id_map.get(chunk.symbol_name)
                all_chunks.append({
                    "text": chunk.text, "file_id": file_id,
                    "symbol_id": sym_id,
                    "line_start": chunk.line_start, "line_end": chunk.line_end,
                })

            pending_imports.append((filepath, file_id, parse_result.imports))

        # Second pass: resolve dependencies now that all files are indexed
        for filepath, file_id, imports in pending_imports:
            for imp in imports:
                if imp.source.startswith("."):
                    file_dir = filepath.parent
                    for ext in config.supported_extensions:
                        candidate = (file_dir / (imp.source + ext)).resolve()
                        if candidate.exists():
                            try:
                                target_rel = str(candidate.relative_to(project_path)).replace("\\", "/")
                            except ValueError:
                                continue
                            target_id = file_id_map.get(target_rel)
                            if target_id:
                                specifier = ", ".join(imp.specifiers) if imp.specifiers else imp.source
                                db.insert_dependency(file_id, target_id, specifier)
                            break

        # Use unique pseudo-embeddings per chunk
        for i, chunk_data in enumerate(all_chunks):
            embedding = [0.0] * 1536
            embedding[i % 1536] = 1.0
            db.insert_chunk(
                chunk_data["text"], embedding, chunk_data["file_id"],
                chunk_data["symbol_id"], chunk_data["line_start"], chunk_data["line_end"],
            )

    def test_index_and_summary(self, tmp_project: Path, db_path: Path):
        config = Config()
        db = Database(db_path)
        self._index_project(tmp_project, db, config)

        summary = do_summary(db)
        assert summary["total_files"] >= 3
        assert summary["total_chunks"] >= 3
        assert summary["total_symbols"] >= 3

    def test_index_and_lookup_imports(self, tmp_project: Path, db_path: Path):
        config = Config()
        db = Database(db_path)
        self._index_project(tmp_project, db, config)

        result = do_lookup(db, file="src/App.tsx", query_type="imports")
        paths = {r["path"] for r in result}
        assert "src/Button.tsx" in paths

    def test_index_and_lookup_importers(self, tmp_project: Path, db_path: Path):
        config = Config()
        db = Database(db_path)
        self._index_project(tmp_project, db, config)

        result = do_lookup(db, file="src/Button.tsx", query_type="importers")
        paths = {r["path"] for r in result}
        assert "src/App.tsx" in paths

    def test_index_and_lookup_exports(self, tmp_project: Path, db_path: Path):
        config = Config()
        db = Database(db_path)
        self._index_project(tmp_project, db, config)

        result = do_lookup(db, file="src/App.tsx", query_type="exports")
        names = {r["name"] for r in result}
        assert "App" in names

    def test_vector_search_returns_results(self, tmp_project: Path, db_path: Path):
        config = Config()
        db = Database(db_path)
        self._index_project(tmp_project, db, config)

        # Use the first chunk's embedding as query (should match itself)
        query_emb = [0.0] * 1536
        query_emb[0] = 1.0
        with patch("codescope.server.mcp_server._embed_query", return_value=query_emb):
            results = do_search("test query", db, limit=5)
        assert len(results) >= 1
        assert all("file_path" in r for r in results)

    def test_keyword_search_works(self, tmp_project: Path, db_path: Path):
        config = Config()
        db = Database(db_path)
        self._index_project(tmp_project, db, config)

        results = db.keyword_search("App", limit=5)
        assert len(results) >= 1

    def test_dependency_tree(self, tmp_project: Path, db_path: Path):
        config = Config()
        db = Database(db_path)
        self._index_project(tmp_project, db, config)

        result = do_lookup(db, file="src/App.tsx", query_type="dependencies")
        paths = {r["path"] for r in result}
        assert "src/Button.tsx" in paths
