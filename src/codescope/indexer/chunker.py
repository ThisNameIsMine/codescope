from dataclasses import dataclass

from codescope.indexer.parser import parse_file, SymbolInfo


@dataclass
class Chunk:
    text: str
    symbol_name: str
    symbol_kind: str
    line_start: int
    line_end: int
    is_exported: bool


def chunk_file(source: str, language: str) -> list[Chunk]:
    """Split source code into semantic chunks based on symbol boundaries."""
    result = parse_file(source, language)
    lines = source.split("\n")

    if not result.symbols:
        return [Chunk(
            text=source,
            symbol_name="<module>",
            symbol_kind="module",
            line_start=1,
            line_end=len(lines),
            is_exported=False,
        )]

    chunks = []
    for symbol in result.symbols:
        context_start = max(1, symbol.line_start - 2)
        chunk_lines = lines[context_start - 1 : symbol.line_end]
        text = "\n".join(chunk_lines)

        chunks.append(Chunk(
            text=text,
            symbol_name=symbol.name,
            symbol_kind=symbol.kind,
            line_start=context_start,
            line_end=symbol.line_end,
            is_exported=symbol.is_exported,
        ))

    return chunks
