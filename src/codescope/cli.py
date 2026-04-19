import os
import time
from pathlib import Path

import click
from dotenv import load_dotenv

load_dotenv()

from codescope.config import Config
from codescope.indexer.file_discovery import discover_files
from codescope.indexer.parser import parse_file
from codescope.indexer.chunker import chunk_file
from codescope.indexer.embedder import generate_embeddings
from codescope.storage.database import Database


@click.group()
def main():
    """CodeScope - Codebase intelligence for LLMs."""
    pass


@main.command()
@click.argument("path", type=click.Path(exists=True))
@click.option("--name", default=None, help="Project name (default: folder name)")
def index(path: str, name: str | None):
    """Index a codebase for semantic and structural search."""
    root = Path(path).resolve()
    config = Config()
    project_name = name or root.name
    db_path = Config.db_path_for_project(project_name)

    database = Database(db_path)

    click.echo(f"Indexing '{project_name}' from {root}...")
    start = time.time()

    # Clear existing index
    database.clear_all()

    # Store project root for reference
    database.conn.execute(
        "CREATE TABLE IF NOT EXISTS project_meta (key TEXT PRIMARY KEY, value TEXT)"
    )
    database.conn.execute(
        "INSERT OR REPLACE INTO project_meta (key, value) VALUES ('root_path', ?)",
        (str(root),),
    )
    database.conn.execute(
        "INSERT OR REPLACE INTO project_meta (key, value) VALUES ('project_name', ?)",
        (project_name,),
    )
    database.conn.commit()

    # Step 1: Discover files
    files = list(discover_files(root, config))
    click.echo(f"Found {len(files)} source files")

    # Step 2: Parse and chunk all files
    all_chunks_data: list[dict] = []
    file_id_map: dict[str, int] = {}
    pending_imports: list[tuple[Path, int, list]] = []

    for filepath in files:
        language = config.supported_extensions[filepath.suffix]
        rel_path = str(filepath.relative_to(root)).replace("\\", "/")
        source = filepath.read_text(encoding="utf-8", errors="replace")
        last_modified = filepath.stat().st_mtime

        try:
            parse_result = parse_file(source, language)
        except Exception as e:
            click.echo(f"  Warning: Failed to parse {rel_path}: {e}")
            continue

        summary = parse_result.generate_summary()
        file_id = database.insert_file(rel_path, language, last_modified, summary)
        file_id_map[rel_path] = file_id

        symbol_id_map: dict[str, int] = {}
        for sym in parse_result.symbols:
            sym_id = database.insert_symbol(
                name=sym.name, kind=sym.kind, file_id=file_id,
                line_start=sym.line_start, line_end=sym.line_end,
                signature=sym.signature, docstring=sym.docstring,
                is_exported=sym.is_exported,
            )
            symbol_id_map[sym.name] = sym_id

        chunks = chunk_file(source, language)
        for chunk in chunks:
            sym_id = symbol_id_map.get(chunk.symbol_name)
            all_chunks_data.append({
                "text": chunk.text,
                "file_id": file_id,
                "symbol_id": sym_id,
                "line_start": chunk.line_start,
                "line_end": chunk.line_end,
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
                            target_rel = str(candidate.relative_to(root)).replace("\\", "/")
                        except ValueError:
                            continue
                        target_id = file_id_map.get(target_rel)
                        if target_id:
                            specifier = ", ".join(imp.specifiers) if imp.specifiers else imp.source
                            database.insert_dependency(file_id, target_id, specifier)
                        break

    click.echo(f"Parsed {len(file_id_map)} files, {len(all_chunks_data)} chunks")

    # Step 3: Generate embeddings
    if all_chunks_data:
        click.echo("Generating embeddings...")
        texts = [c["text"] for c in all_chunks_data]
        embeddings = generate_embeddings(texts, config)

        # Step 4: Store chunks with embeddings
        for chunk_data, embedding in zip(all_chunks_data, embeddings):
            database.insert_chunk(
                text=chunk_data["text"],
                embedding=embedding,
                file_id=chunk_data["file_id"],
                symbol_id=chunk_data["symbol_id"],
                line_start=chunk_data["line_start"],
                line_end=chunk_data["line_end"],
            )

    elapsed = time.time() - start
    click.echo(f"Done! Indexed in {elapsed:.1f}s")
    summary = database.get_summary()
    click.echo(f"  Project: {project_name}")
    click.echo(f"  DB: {db_path}")
    click.echo(f"  Files: {summary['total_files']}")
    click.echo(f"  Symbols: {summary['total_symbols']}")
    click.echo(f"  Chunks: {summary['total_chunks']}")
    click.echo(f"  Languages: {', '.join(f'{k}({v})' for k, v in summary['languages'].items())}")


@main.command("list")
def list_projects():
    """List all indexed projects."""
    projects = Config.list_projects()
    if not projects:
        click.echo("No indexed projects found.")
        return
    click.echo(f"{'Project':<30} {'DB Path'}")
    click.echo("-" * 70)
    for p in projects:
        db = Database(p["db_path"])
        s = db.get_summary()
        click.echo(f"{p['name']:<30} {s['total_files']} files, {s['total_chunks']} chunks")


@main.command()
def serve():
    """Start the MCP server (serves all indexed projects)."""
    projects = Config.list_projects()
    if not projects:
        click.echo("No indexed projects. Run 'codescope index <path>' first.", err=True)
        raise SystemExit(1)
    click.echo(f"Serving {len(projects)} project(s): {', '.join(p['name'] for p in projects)}", err=True)
    from codescope.server.mcp_server import mcp
    mcp.run()
