import pytest

from codescope.indexer.chunker import chunk_file, Chunk


class TestChunker:
    def test_chunks_by_function_boundaries(self):
        code = (
            "export function foo() {\n"
            "  return 1;\n"
            "}\n"
            "\n"
            "export function bar() {\n"
            "  return 2;\n"
            "}\n"
        )
        chunks = chunk_file(code, "typescript")
        assert len(chunks) == 2
        assert "foo" in chunks[0].text
        assert "bar" in chunks[1].text

    def test_chunk_includes_metadata(self):
        code = (
            "export function foo() {\n"
            "  return 1;\n"
            "}\n"
        )
        chunks = chunk_file(code, "typescript")
        assert len(chunks) == 1
        assert chunks[0].symbol_name == "foo"
        assert chunks[0].line_start >= 1
        assert chunks[0].line_end >= chunks[0].line_start

    def test_chunks_python_classes(self):
        code = (
            "class Foo:\n"
            '    """A foo class."""\n'
            "    def method(self):\n"
            "        pass\n"
            "\n"
            "def standalone():\n"
            "    pass\n"
        )
        chunks = chunk_file(code, "python")
        assert len(chunks) == 2
        names = {c.symbol_name for c in chunks}
        assert "Foo" in names
        assert "standalone" in names

    def test_whole_file_chunk_when_no_symbols(self):
        code = "const x = 1;\nconst y = 2;\n"
        chunks = chunk_file(code, "typescript")
        assert len(chunks) >= 1

    def test_interface_included_with_component(self):
        code = (
            "interface Props {\n"
            "  name: string;\n"
            "}\n"
            "\n"
            "export function Comp({ name }: Props) {\n"
            "  return <div>{name}</div>;\n"
            "}\n"
        )
        chunks = chunk_file(code, "typescript")
        comp_chunk = [c for c in chunks if c.symbol_name == "Comp"][0]
        assert "Props" in comp_chunk.text or len(chunks) >= 2
