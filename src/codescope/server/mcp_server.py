import os
import re
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from codescope.config import Config
from codescope.storage.database import Database

mcp = FastMCP("codescope")

_databases: dict[str, Database] = {}
_config = Config()


def _load_databases() -> dict[str, Database]:
    global _databases
    if not _databases:
        projects = Config.list_projects()
        for p in projects:
            _databases[p["name"]] = Database(p["db_path"])
    return _databases


def _get_db(project: str | None = None) -> Database:
    dbs = _load_databases()
    if not dbs:
        raise RuntimeError("No indexed projects. Run 'codescope index <path>' first.")
    if project:
        if project not in dbs:
            raise ValueError(f"Project '{project}' not found. Available: {', '.join(dbs.keys())}")
        return dbs[project]
    # If only one project, use it
    if len(dbs) == 1:
        return next(iter(dbs.values()))
    raise ValueError(f"Multiple projects indexed. Specify 'project' parameter. Available: {', '.join(dbs.keys())}")


def _embed_query(text: str) -> list[float]:
    from openai import OpenAI
    client = OpenAI()
    response = client.embeddings.create(model=_config.embedding_model, input=[text])
    return response.data[0].embedding


# --- Tool logic (testable without MCP) ---

def do_search(query: str, db: Database, limit: int = 10, language: str | None = None) -> list[dict]:
    query_embedding = _embed_query(query)
    results = db.vector_search(query_embedding, limit=limit, language=language)
    return [
        {
            "file_path": r["file_path"],
            "lines": f"{r['line_start']}-{r['line_end']}",
            "symbol_name": r.get("symbol_name", ""),
            "relevance_score": round(1 - r.get("distance", 0), 3),
            "snippet": r["text"][:200],
            "summary": r.get("file_summary", ""),
        }
        for r in results
    ]


def do_lookup(db: Database, file: str | None = None, symbol: str | None = None, query_type: str = "imports") -> list[dict]:
    if query_type == "imports" and file:
        f = db.get_file_by_path(file)
        if not f:
            return []
        return db.get_imports(f["id"])

    elif query_type == "importers" and file:
        f = db.get_file_by_path(file)
        if not f:
            return []
        return db.get_importers(f["id"])

    elif query_type == "exports" and file:
        f = db.get_file_by_path(file)
        if not f:
            return []
        exports = db.get_exports(f["id"])
        return [{"name": e["name"], "kind": e["kind"], "signature": e["signature"], "line": e["line_start"]} for e in exports]

    elif query_type == "signature" and symbol:
        rows = db.conn.execute(
            "SELECT s.name, s.kind, s.signature, s.docstring, f.path "
            "FROM symbols s JOIN files f ON s.file_id = f.id "
            "WHERE s.name = ?", (symbol,)
        ).fetchall()
        return [{"name": r["name"], "kind": r["kind"], "signature": r["signature"],
                 "docstring": r["docstring"], "file": r["path"]} for r in rows]

    elif query_type == "dependencies" and file:
        f = db.get_file_by_path(file)
        if not f:
            return []
        return db.get_dependency_tree(f["id"])

    return []


def do_summary(db: Database, path: str | None = None) -> dict:
    return db.get_summary(path_prefix=path)


def do_analyze_robustness(db: Database, path: str, depth: str = "shallow") -> list[dict]:
    """Analyze functions for missing null/undefined guards."""
    results = []

    if path.endswith((".ts", ".tsx", ".js", ".jsx", ".py")):
        files = [db.get_file_by_path(path)]
    else:
        rows = db.conn.execute("SELECT * FROM files WHERE path LIKE ?", (f"{path}%",)).fetchall()
        files = list(rows)

    for f in files:
        if not f:
            continue
        symbols = db.get_symbols_for_file(f["id"])
        for sym in symbols:
            if sym["kind"] not in ("function", "component"):
                continue
            sig = sym["signature"]
            if not sig:
                continue

            risks = []
            if "?" in sig:
                optional_params = re.findall(r"(\w+)\?", sig)
                for p in optional_params:
                    risks.append({
                        "param": p,
                        "risk": f"Optional parameter '{p}' may be undefined",
                        "suggestion": f"Add null/undefined check for '{p}' before use",
                    })
            if "| null" in sig or "| undefined" in sig:
                nullable_params = re.findall(r"(\w+):\s*\w+\s*\|\s*(?:null|undefined)", sig)
                for p in nullable_params:
                    risks.append({
                        "param": p,
                        "risk": f"Nullable parameter '{p}' may be null/undefined",
                        "suggestion": f"Add null guard for '{p}' before use",
                    })
            if "Optional" in sig or "| None" in sig:
                optional_params = re.findall(r"(\w+):\s*Optional", sig)
                optional_params += re.findall(r"(\w+)\s*=\s*None", sig)
                for p in optional_params:
                    risks.append({
                        "param": p,
                        "risk": f"Optional parameter '{p}' may be None",
                        "suggestion": f"Add None check for '{p}' before use",
                    })

            for risk in risks:
                results.append({
                    "file": f["path"],
                    "function": sym["name"],
                    **risk,
                })

    if depth == "deep" and results:
        for f in files:
            if not f:
                continue
            deps = db.get_dependency_tree(f["id"])
            for dep in deps:
                dep_file = db.get_file_by_path(dep["path"])
                if dep_file:
                    dep_results = do_analyze_robustness(db, dep["path"], depth="shallow")
                    results.extend(dep_results)

    return results


# --- MCP Tool Definitions ---

@mcp.tool()
def search(query: str, project: str | None = None, limit: int = 10, language: str | None = None) -> list[dict]:
    """Search the codebase using natural language. Returns relevant code files and snippets.

    Use this when you have a symptom or concept and need to find the relevant code.
    Example: search("video preview flickering when switching scenes")

    Args:
        query: Natural language description of what you're looking for
        project: Project name (optional if only one project is indexed)
        limit: Max results to return
        language: Filter by language (e.g., "typescript", "python")
    """
    return do_search(query, _get_db(project), limit=limit, language=language)


@mcp.tool()
def lookup(
    query_type: str,
    file: str | None = None,
    symbol: str | None = None,
    project: str | None = None,
) -> list[dict]:
    """Query structural metadata about code. Use after search() to trace dependencies.

    Args:
        query_type: One of "imports", "importers", "exports", "signature", "dependencies"
        file: File path (relative, as shown in search results)
        symbol: Symbol name (for "signature" queries)
        project: Project name (optional if only one project is indexed)
    """
    return do_lookup(_get_db(project), file=file, symbol=symbol, query_type=query_type)


@mcp.tool()
def summary(project: str | None = None, path: str | None = None) -> dict:
    """Get a project overview: file counts, languages, most-imported files.

    Args:
        project: Project name (optional if only one project is indexed)
        path: Subdirectory to summarize (optional)
    """
    return do_summary(_get_db(project), path=path)


@mcp.tool()
def analyze_robustness(path: str, project: str | None = None, depth: str = "shallow") -> list[dict]:
    """Find functions with potentially unguarded optional/nullable parameters.

    Args:
        path: File or directory path to analyze
        project: Project name (optional if only one project is indexed)
        depth: "shallow" (just this path) or "deep" (follow dependency chain)
    """
    return do_analyze_robustness(_get_db(project), path=path, depth=depth)


@mcp.tool()
def list_projects() -> list[dict]:
    """List all indexed projects available for querying."""
    projects = Config.list_projects()
    result = []
    for p in projects:
        db = Database(p["db_path"])
        s = db.get_summary()
        result.append({
            "name": p["name"],
            "files": s["total_files"],
            "symbols": s["total_symbols"],
            "chunks": s["total_chunks"],
            "languages": s["languages"],
        })
    return result
