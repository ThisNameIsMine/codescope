import sqlite3
import struct
from pathlib import Path

import sqlite_vec


def _serialize_f32(vec: list[float]) -> bytes:
    """Serialize a list of floats to a compact binary format for sqlite-vec."""
    return struct.pack(f"{len(vec)}f", *vec)


class Database:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.enable_load_extension(True)
        sqlite_vec.load(self.conn)
        self.conn.enable_load_extension(False)
        self._create_tables()

    def _create_tables(self):
        self.conn.executescript("""
            CREATE TABLE IF NOT EXISTS files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                path TEXT UNIQUE NOT NULL,
                language TEXT NOT NULL,
                last_modified REAL NOT NULL,
                summary TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS symbols (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                kind TEXT NOT NULL,
                file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
                line_start INTEGER NOT NULL,
                line_end INTEGER NOT NULL,
                signature TEXT DEFAULT '',
                docstring TEXT DEFAULT '',
                is_exported BOOLEAN DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                text TEXT NOT NULL,
                file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
                symbol_id INTEGER REFERENCES symbols(id) ON DELETE SET NULL,
                line_start INTEGER NOT NULL,
                line_end INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS dependencies (
                source_file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
                target_file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
                import_specifier TEXT NOT NULL,
                PRIMARY KEY (source_file_id, target_file_id, import_specifier)
            );

            CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
                text, content=chunks, content_rowid=id
            );

            CREATE VIRTUAL TABLE IF NOT EXISTS symbols_fts USING fts5(
                name, docstring, content=symbols, content_rowid=id
            );
        """)

        self.conn.execute("""
            CREATE VIRTUAL TABLE IF NOT EXISTS chunk_embeddings USING vec0(
                embedding float[1536]
            )
        """)
        self.conn.commit()

    def insert_file(self, path: str, language: str, last_modified: float, summary: str) -> int:
        cursor = self.conn.execute(
            "INSERT INTO files (path, language, last_modified, summary) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(path) DO UPDATE SET language=excluded.language, "
            "last_modified=excluded.last_modified, summary=excluded.summary "
            "RETURNING id",
            (path, language, last_modified, summary),
        )
        row = cursor.fetchone()
        self.conn.commit()
        return row[0]

    def get_file_by_path(self, path: str) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM files WHERE path = ?", (path,)).fetchone()

    def insert_symbol(
        self, name: str, kind: str, file_id: int, line_start: int, line_end: int,
        signature: str, docstring: str, is_exported: bool,
    ) -> int:
        cursor = self.conn.execute(
            "INSERT INTO symbols (name, kind, file_id, line_start, line_end, signature, docstring, is_exported) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?) RETURNING id",
            (name, kind, file_id, line_start, line_end, signature, docstring, is_exported),
        )
        row = cursor.fetchone()
        self.conn.execute(
            "INSERT INTO symbols_fts (rowid, name, docstring) VALUES (?, ?, ?)",
            (row[0], name, docstring),
        )
        self.conn.commit()
        return row[0]

    def get_exports(self, file_id: int) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM symbols WHERE file_id = ? AND is_exported = 1", (file_id,)
        ).fetchall()

    def get_symbols_for_file(self, file_id: int) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM symbols WHERE file_id = ?", (file_id,)
        ).fetchall()

    def insert_dependency(self, source_file_id: int, target_file_id: int, import_specifier: str):
        self.conn.execute(
            "INSERT OR IGNORE INTO dependencies (source_file_id, target_file_id, import_specifier) "
            "VALUES (?, ?, ?)",
            (source_file_id, target_file_id, import_specifier),
        )
        self.conn.commit()

    def get_imports(self, file_id: int) -> list[dict]:
        rows = self.conn.execute(
            "SELECT f.path, d.import_specifier FROM dependencies d "
            "JOIN files f ON d.target_file_id = f.id "
            "WHERE d.source_file_id = ?",
            (file_id,),
        ).fetchall()
        return [{"path": r["path"], "import_specifier": r["import_specifier"]} for r in rows]

    def get_importers(self, file_id: int) -> list[dict]:
        rows = self.conn.execute(
            "SELECT f.path, d.import_specifier FROM dependencies d "
            "JOIN files f ON d.source_file_id = f.id "
            "WHERE d.target_file_id = ?",
            (file_id,),
        ).fetchall()
        return [{"path": r["path"], "import_specifier": r["import_specifier"]} for r in rows]

    def insert_chunk(
        self, text: str, embedding: list[float], file_id: int,
        symbol_id: int | None, line_start: int, line_end: int,
    ) -> int:
        cursor = self.conn.execute(
            "INSERT INTO chunks (text, file_id, symbol_id, line_start, line_end) "
            "VALUES (?, ?, ?, ?, ?) RETURNING id",
            (text, file_id, symbol_id, line_start, line_end),
        )
        chunk_id = cursor.fetchone()[0]
        self.conn.execute(
            "INSERT INTO chunk_embeddings (rowid, embedding) VALUES (?, ?)",
            (chunk_id, _serialize_f32(embedding)),
        )
        self.conn.execute(
            "INSERT INTO chunks_fts (rowid, text) VALUES (?, ?)",
            (chunk_id, text),
        )
        self.conn.commit()
        return chunk_id

    def vector_search(self, query_embedding: list[float], limit: int = 10, language: str | None = None) -> list[dict]:
        query_bytes = _serialize_f32(query_embedding)
        # sqlite-vec requires k=? in the WHERE clause for KNN queries
        # Language filter must be applied after the KNN search
        fetch_limit = limit * 3 if language else limit
        sql = """
            SELECT c.id, c.text, c.line_start, c.line_end, c.symbol_id,
                   f.path as file_path, f.language, f.summary as file_summary,
                   s.name as symbol_name, s.kind as symbol_kind, s.signature,
                   ce.distance
            FROM chunk_embeddings ce
            JOIN chunks c ON c.id = ce.rowid
            JOIN files f ON c.file_id = f.id
            LEFT JOIN symbols s ON c.symbol_id = s.id
            WHERE ce.embedding MATCH ? AND k = ?
        """
        params: list = [query_bytes, fetch_limit]
        rows = self.conn.execute(sql, params).fetchall()
        results = [dict(r) for r in rows]
        if language:
            results = [r for r in results if r["language"] == language]
        return results[:limit]

    def keyword_search(self, query: str, limit: int = 10) -> list[dict]:
        rows = self.conn.execute(
            "SELECT c.id, c.text, c.line_start, c.line_end, "
            "f.path as file_path, s.name as symbol_name "
            "FROM chunks_fts fts "
            "JOIN chunks c ON c.id = fts.rowid "
            "JOIN files f ON c.file_id = f.id "
            "LEFT JOIN symbols s ON c.symbol_id = s.id "
            "WHERE chunks_fts MATCH ? LIMIT ?",
            (query, limit),
        ).fetchall()
        return [dict(r) for r in rows]

    def clear_all(self):
        for table in ["chunk_embeddings", "chunks_fts", "symbols_fts", "dependencies", "chunks", "symbols", "files"]:
            self.conn.execute(f"DELETE FROM {table}")
        self.conn.commit()

    def get_summary(self, path_prefix: str | None = None) -> dict:
        where = ""
        params: list = []
        if path_prefix:
            where = "WHERE path LIKE ?"
            params = [f"{path_prefix}%"]

        total = self.conn.execute(f"SELECT COUNT(*) FROM files {where}", params).fetchone()[0]
        lang_rows = self.conn.execute(
            f"SELECT language, COUNT(*) as cnt FROM files {where} GROUP BY language", params
        ).fetchall()
        languages = {r["language"]: r["cnt"] for r in lang_rows}

        symbol_count = self.conn.execute("SELECT COUNT(*) FROM symbols").fetchone()[0]
        chunk_count = self.conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]

        top_imported = self.conn.execute(
            "SELECT f.path, COUNT(*) as import_count "
            "FROM dependencies d JOIN files f ON d.target_file_id = f.id "
            "GROUP BY d.target_file_id ORDER BY import_count DESC LIMIT 10"
        ).fetchall()

        return {
            "total_files": total,
            "languages": languages,
            "total_symbols": symbol_count,
            "total_chunks": chunk_count,
            "most_imported": [{"path": r["path"], "import_count": r["import_count"]} for r in top_imported],
        }

    def get_dependency_tree(self, file_id: int, depth: int = 5) -> list[dict]:
        """Recursively get all dependencies of a file."""
        visited = set()
        result = []

        def _walk(fid: int, current_depth: int):
            if fid in visited or current_depth <= 0:
                return
            visited.add(fid)
            imports = self.get_imports(fid)
            for imp in imports:
                target = self.get_file_by_path(imp["path"])
                if target:
                    result.append({"path": imp["path"], "specifier": imp["import_specifier"], "depth": depth - current_depth + 1})
                    _walk(target["id"], current_depth - 1)

        _walk(file_id, depth)
        return result
