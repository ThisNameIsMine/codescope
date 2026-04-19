# CodeScope

Codebase intelligence MCP server that lets LLMs find relevant code in 1-2 calls instead of 10+ turns of grepping and reading files.

Indexes your codebase into a searchable SQLite database combining semantic search (embeddings) with structural queries (AST metadata). Exposes everything as MCP tools that Claude Code or any MCP-compatible LLM agent can call directly.

## The Problem

When you ask an LLM to fix a bug starting from a symptom ("checkout fails when applying a discount code"), it spends most of its time fumbling through files trying to locate the relevant code. By the time it finds what it needs, you've burned through context and patience.

## The Solution

Index your codebase once. Then the LLM can:

- **`search("checkout discount code validation failing")`** - semantic search finds `CheckoutForm.tsx`, `DiscountService.ts` instantly
- **`lookup(file="DiscountService.ts", query_type="imports")`** - shows the full dependency chain
- **`analyze_robustness(path="src/services/")`** - flags optional params missing null guards

## Who This Is For

Developers who use LLM coding assistants (Claude Code, Copilot, Cursor, etc.) and are tired of watching them waste turns exploring the codebase. Works best on medium-to-large projects where file discovery is the bottleneck.

## Setup

### Prerequisites

- Python 3.12+
- An OpenAI API key (for generating embeddings)

### Install

```bash
git clone <repo-url> codescope
cd codescope
python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS/Linux
source .venv/bin/activate

pip install -e ".[dev]"
```

### Configure API Key

Create a `.env` file in the project root:

```
OPENAI_API_KEY=sk-your-key-here
```

## Usage

### 1. Index a Project

```bash
codescope index /path/to/your/project
```

This parses all supported files (TypeScript, JavaScript, Python), extracts symbols and dependencies via tree-sitter, generates embeddings via OpenAI, and stores everything in a local SQLite database.

Takes about 60 seconds for a 370-file project. Costs roughly $0.01 in OpenAI API usage.

Indexes are stored centrally under `.codescope/<project-name>/index.db` inside the CodeScope directory. Nothing is written to your actual project.

```bash
# Custom project name
codescope index /path/to/project --name my-project

# List indexed projects
codescope list

# Re-index after code changes (overwrites previous index)
codescope index /path/to/project
```

### 2. Connect to Claude Code

Add to your Claude Code MCP configuration:

```json
{
  "mcpServers": {
    "codescope": {
      "command": "/path/to/codescope/.venv/Scripts/python",
      "args": ["-m", "codescope.cli", "serve"],
      "cwd": "/path/to/codescope"
    }
  }
}
```

The server loads all indexed projects. No per-project config needed.

### 3. Use It

In your Claude Code session, the LLM now has access to these tools:

| Tool | Purpose |
|------|---------|
| `search(query)` | Find code by natural language description |
| `lookup(query_type, file/symbol)` | Trace imports, exports, dependencies |
| `summary()` | Project overview with key entry points |
| `analyze_robustness(path)` | Find missing null/undefined guards |
| `list_projects()` | Show all indexed projects |

Typical hotfix workflow:

```
You:  "Checkout fails when applying a discount code"
LLM:  calls search("checkout discount code validation")
      → CheckoutForm.tsx, DiscountService.ts, useCart.ts
LLM:  calls lookup(file="DiscountService.ts", query_type="dependencies")
      → PricingEngine, CartContext, PromotionValidator
LLM:  reads those 4 files and starts fixing (2 turns instead of 12)
```

## Supported Languages

- TypeScript / TSX
- JavaScript / JSX
- Python

Adding a new language requires writing a tree-sitter parser adapter. The infrastructure (embeddings, storage, MCP) is language-agnostic.

## Architecture

```
codescope index <path>
  ├─ File Discovery     (.gitignore-aware directory walk)
  ├─ AST Parsing        (tree-sitter extracts symbols, imports, signatures)
  ├─ Semantic Chunking  (split by function/class boundaries)
  ├─ Embedding          (OpenAI text-embedding-3-small)
  └─ SQLite Storage     (sqlite-vec for vectors, FTS5 for keywords)

codescope serve
  └─ MCP Server (FastMCP, stdio transport)
      ├─ search         (cosine similarity on embeddings)
      ├─ lookup         (SQL queries on AST metadata)
      ├─ summary        (aggregate stats)
      ├─ analyze_robustness (signature-level null safety check)
      └─ list_projects  (registry of indexed codebases)
```

## Development

```bash
# Run tests
pytest tests/ -v

# Run a specific test file
pytest tests/test_parser.py -v
```

## License

MIT
