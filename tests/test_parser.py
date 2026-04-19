from pathlib import Path

import pytest

from codescope.indexer.parser import parse_file, ParseResult, SymbolInfo, ImportInfo


class TestParseTypeScript:
    def test_extracts_exports(self):
        code = (
            'export function App({ title }: AppProps) {\n'
            '  return <div>{title}</div>;\n'
            '}\n'
        )
        result = parse_file(code, "typescript")
        exports = [s for s in result.symbols if s.is_exported]
        assert len(exports) == 1
        assert exports[0].name == "App"
        assert exports[0].kind == "function"

    def test_extracts_imports(self):
        code = (
            'import { useState } from "react";\n'
            'import { Button } from "./Button";\n'
        )
        result = parse_file(code, "typescript")
        assert len(result.imports) == 2
        sources = {i.source for i in result.imports}
        assert "react" in sources
        assert "./Button" in sources

    def test_extracts_import_specifiers(self):
        code = 'import { useState, useEffect } from "react";\n'
        result = parse_file(code, "typescript")
        assert len(result.imports) == 1
        assert "useState" in result.imports[0].specifiers
        assert "useEffect" in result.imports[0].specifiers

    def test_extracts_interfaces(self):
        code = (
            "interface UserProps {\n"
            "  name: string;\n"
            "  email?: string;\n"
            "  age: number | null;\n"
            "}\n"
        )
        result = parse_file(code, "typescript")
        iface = [s for s in result.symbols if s.kind == "interface"]
        assert len(iface) == 1
        assert iface[0].name == "UserProps"

    def test_extracts_function_params(self):
        code = (
            'export function greet(name: string, greeting?: string): string {\n'
            '  return `${greeting || "Hello"}, ${name}`;\n'
            '}\n'
        )
        result = parse_file(code, "typescript")
        fn = result.symbols[0]
        assert fn.name == "greet"
        assert len(fn.params) == 2
        assert fn.params[0].name == "name"
        assert fn.params[0].type_annotation == "string"
        assert fn.params[0].is_optional is False
        assert fn.params[1].name == "greeting"
        assert fn.params[1].is_optional is True

    def test_extracts_type_aliases(self):
        code = 'export type Theme = "light" | "dark";\n'
        result = parse_file(code, "typescript")
        types = [s for s in result.symbols if s.kind == "type"]
        assert len(types) == 1
        assert types[0].name == "Theme"

    def test_extracts_const_exports(self):
        code = 'export const MAX_COUNT = 100;\n'
        result = parse_file(code, "typescript")
        exports = [s for s in result.symbols if s.is_exported]
        assert len(exports) == 1
        assert exports[0].name == "MAX_COUNT"

    def test_line_numbers_are_1_indexed(self):
        code = (
            "// comment\n"
            "export function foo() {\n"
            "  return 1;\n"
            "}\n"
        )
        result = parse_file(code, "typescript")
        fn = [s for s in result.symbols if s.name == "foo"][0]
        assert fn.line_start == 2
        assert fn.line_end == 4


class TestParsePython:
    def test_extracts_functions(self):
        code = (
            "def add(a: int, b: int) -> int:\n"
            '    """Add two numbers."""\n'
            "    return a + b\n"
        )
        result = parse_file(code, "python")
        assert len(result.symbols) == 1
        fn = result.symbols[0]
        assert fn.name == "add"
        assert fn.kind == "function"
        assert fn.docstring == "Add two numbers."

    def test_extracts_classes(self):
        code = (
            "class DataProcessor:\n"
            '    """Process data."""\n'
            "    def __init__(self, source: str):\n"
            "        self.source = source\n"
        )
        result = parse_file(code, "python")
        classes = [s for s in result.symbols if s.kind == "class"]
        assert len(classes) == 1
        assert classes[0].name == "DataProcessor"
        assert classes[0].docstring == "Process data."

    def test_extracts_python_imports(self):
        code = (
            "from typing import Optional\n"
            "import os\n"
            "from pathlib import Path\n"
        )
        result = parse_file(code, "python")
        sources = {i.source for i in result.imports}
        assert "typing" in sources
        assert "os" in sources
        assert "pathlib" in sources

    def test_extracts_optional_params(self):
        code = (
            "def greet(name: str, greeting: str = 'Hello') -> str:\n"
            "    return f'{greeting}, {name}!'\n"
        )
        result = parse_file(code, "python")
        fn = result.symbols[0]
        assert len(fn.params) == 2
        assert fn.params[0].name == "name"
        assert fn.params[0].is_optional is False
        assert fn.params[1].name == "greeting"
        assert fn.params[1].is_optional is True


class TestParseResult:
    def test_generates_summary(self):
        code = (
            'import { useState } from "react";\n'
            "export function App() { return <div/>; }\n"
            "export function helper() { return 1; }\n"
        )
        result = parse_file(code, "typescript")
        summary = result.generate_summary()
        assert "App" in summary
        assert "helper" in summary
