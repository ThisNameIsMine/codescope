# CodeScope - Codebase Intelligence MCP Server

## What This Is

CodeScope indexes codebases into a searchable database (embeddings + AST metadata) and exposes MCP tools for fast code discovery. Instead of spending 10+ turns grepping and reading files to find relevant code, use these tools to locate it in 1-2 calls.

## When To Use

- **Starting a hotfix** and you have a symptom but don't know which files to touch
- **Exploring unfamiliar code** and need to understand what connects to what
- **Tracing dependencies** to understand impact of a change
- **Checking robustness** for missing null/undefined guards before a release

## Available MCP Tools

### `search` - Find code by describing what you need

The primary discovery tool. Accepts natural language - describe the behavior, symptom, or concept.

```
search("animation preview flickering when switching scenes")
search("user authentication session handling")
search("file upload to S3 storage")
```

**Parameters:**
- `query` (required): Natural language description
- `project`: Project name. Optional if only one project indexed.
- `limit`: Max results (default 10)
- `language`: Filter by "typescript", "python", etc.

**Returns:** Ranked list with file_path, line range, symbol name, relevance score, code snippet.

### `lookup` - Trace structure and dependencies

Use after `search` to understand how code connects. Precise structural queries.

```
lookup(query_type="imports", file="src/components/LivePreview.tsx")
lookup(query_type="importers", file="src/lib/editorStore.ts")
lookup(query_type="exports", file="src/lib/animation/keyframe-types.ts")
lookup(query_type="signature", symbol="renderFrame")
lookup(query_type="dependencies", file="src/components/LivePreview.tsx")
```

**Parameters:**
- `query_type` (required): One of `imports`, `importers`, `exports`, `signature`, `dependencies`
- `file`: Relative file path (as shown in search results)
- `symbol`: Symbol name (for `signature` queries)
- `project`: Project name

**Query types explained:**
- `imports`: What does this file import? Returns files and specifiers.
- `importers`: What files import this? Shows downstream dependents.
- `exports`: What does this file export? Names, kinds, signatures.
- `signature`: Full function/component signature with parameter types.
- `dependencies`: Recursive dependency tree from this file.

### `summary` - Project overview

Quick orientation at session start. Shows file counts, languages, and most-imported files (key entry points).

```
summary()
summary(path="src/editor/")
```

### `analyze_robustness` - Find missing null guards

Scans function signatures for optional/nullable parameters that might lack guards.

```
analyze_robustness(path="src/editor/")
analyze_robustness(path="src/components/LivePreview.tsx", depth="deep")
```

**Parameters:**
- `path` (required): File or directory to analyze
- `depth`: `"shallow"` (default) or `"deep"` (follows dependency chain)
- `project`: Project name

### `list_projects` - Show indexed projects

```
list_projects()
```

Returns all available projects with file/symbol/chunk counts.

## Recommended Workflow

### Hotfix from a symptom

```
1. search("the symptom or broken behavior")         → find entry point files
2. lookup(file="top_result.tsx", query_type="imports") → understand dependencies  
3. Read the 3-4 identified files                      → now you have full context
4. Fix the bug                                        → targeted, informed fix
```

### Understanding unfamiliar area

```
1. summary(path="src/some-module/")                  → what's in this area
2. search("what this module does conceptually")      → find key files
3. lookup(file="key_file.ts", query_type="importers") → who depends on this
```

### Pre-change impact analysis

```
1. lookup(file="file-to-change.ts", query_type="importers") → who uses this
2. analyze_robustness(path="file-to-change.ts", depth="deep") → safety issues
```

## Managing Indexes

Indexes are stored centrally at `C:/Users/Lenovo/webapp/codescope/.codescope/<project>/index.db`. Nothing is stored in actual project directories.

```bash
# Index a project (run from codescope dir, or use full paths)
.venv/Scripts/python -m codescope.cli index /path/to/project

# Custom project name
.venv/Scripts/python -m codescope.cli index /path/to/project --name my-name

# List indexed projects
.venv/Scripts/python -m codescope.cli list

# Re-index after code changes (same command, overwrites old index)
.venv/Scripts/python -m codescope.cli index /path/to/project
```

Indexing takes ~60s for a 370-file project and costs ~$0.01 in OpenAI embeddings.

## Technical Details

- **Supported languages:** TypeScript, JavaScript (TSX/JSX), Python
- **Parsing:** tree-sitter for AST extraction (symbols, imports, exports, signatures)
- **Search:** OpenAI text-embedding-3-small embeddings + sqlite-vec cosine similarity
- **Storage:** Single SQLite file per project with FTS5 for keyword search
- **Dependencies:** Resolved from import statements, supports relative imports
