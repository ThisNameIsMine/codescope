"""Tree-sitter AST parser for extracting symbols and imports from source code."""

from __future__ import annotations

from dataclasses import dataclass, field

from tree_sitter import Language, Parser, Node


@dataclass
class ParamInfo:
    name: str
    type_annotation: str = ""
    is_optional: bool = False
    has_default: bool = False


@dataclass
class SymbolInfo:
    name: str
    kind: str  # 'function' | 'component' | 'class' | 'type' | 'interface'
    line_start: int  # 1-indexed
    line_end: int  # 1-indexed
    signature: str = ""
    docstring: str = ""
    is_exported: bool = False
    params: list[ParamInfo] = field(default_factory=list)


@dataclass
class ImportInfo:
    source: str
    specifiers: list[str] = field(default_factory=list)
    is_default: bool = False


@dataclass
class ParseResult:
    symbols: list[SymbolInfo] = field(default_factory=list)
    imports: list[ImportInfo] = field(default_factory=list)

    def generate_summary(self) -> str:
        exported = [s for s in self.symbols if s.is_exported]
        if not exported:
            exported = self.symbols
        parts = []
        for s in exported:
            parts.append(f"{s.kind} {s.name}")
        return "Exports: " + ", ".join(parts) if parts else "No symbols found"


def _get_language(lang_name: str) -> Language:
    """Load the tree-sitter language grammar."""
    if lang_name in ("typescript", "tsx"):
        import tree_sitter_typescript
        return Language(tree_sitter_typescript.language_tsx())
    elif lang_name == "javascript":
        import tree_sitter_javascript
        return Language(tree_sitter_javascript.language())
    elif lang_name == "python":
        import tree_sitter_python
        return Language(tree_sitter_python.language())
    else:
        raise ValueError(f"Unsupported language: {lang_name}")


def _node_text(node: Node) -> str:
    """Get the text content of a tree-sitter node."""
    return node.text.decode("utf-8") if node.text else ""


def _strip_quotes(s: str) -> str:
    """Remove surrounding quotes from a string."""
    if len(s) >= 2 and s[0] in ('"', "'", "`") and s[-1] == s[0]:
        return s[1:-1]
    return s


# ---------------------------------------------------------------------------
# TypeScript / TSX parsing
# ---------------------------------------------------------------------------


def _extract_ts_params(params_node: Node) -> list[ParamInfo]:
    """Extract parameter info from a formal_parameters node."""
    params = []
    if params_node is None:
        return params
    for child in params_node.children:
        if child.type in ("required_parameter", "optional_parameter"):
            is_optional = child.type == "optional_parameter"
            # Name can be under "pattern" (for destructured) or "name" field
            name_node = child.child_by_field_name("pattern") or child.child_by_field_name("name")
            name = _node_text(name_node) if name_node else ""
            type_node = child.child_by_field_name("type")
            type_ann = ""
            if type_node:
                # type node is a type_annotation, get its child (the actual type)
                type_ann = _node_text(type_node)
                # Strip leading ": " if present
                if type_ann.startswith(": "):
                    type_ann = type_ann[2:]
                elif type_ann.startswith(":"):
                    type_ann = type_ann[1:].strip()
            params.append(ParamInfo(
                name=name,
                type_annotation=type_ann,
                is_optional=is_optional,
            ))
    return params


def _extract_ts_function(node: Node, is_exported: bool = False) -> SymbolInfo | None:
    """Extract a function declaration."""
    name_node = node.child_by_field_name("name")
    if not name_node:
        return None
    name = _node_text(name_node)
    params_node = node.child_by_field_name("parameters")
    params = _extract_ts_params(params_node)
    return SymbolInfo(
        name=name,
        kind="function",
        line_start=node.start_point[0] + 1,
        line_end=node.end_point[0] + 1,
        is_exported=is_exported,
        params=params,
        signature=_node_text(node).split("{")[0].strip() if "{" in _node_text(node) else _node_text(node),
    )


def _extract_ts_class(node: Node, is_exported: bool = False) -> SymbolInfo | None:
    """Extract a class declaration."""
    name_node = node.child_by_field_name("name")
    if not name_node:
        return None
    return SymbolInfo(
        name=_node_text(name_node),
        kind="class",
        line_start=node.start_point[0] + 1,
        line_end=node.end_point[0] + 1,
        is_exported=is_exported,
    )


def _extract_ts_interface(node: Node, is_exported: bool = False) -> SymbolInfo | None:
    """Extract an interface declaration."""
    name_node = node.child_by_field_name("name")
    if not name_node:
        return None
    return SymbolInfo(
        name=_node_text(name_node),
        kind="interface",
        line_start=node.start_point[0] + 1,
        line_end=node.end_point[0] + 1,
        is_exported=is_exported,
    )


def _extract_ts_type_alias(node: Node, is_exported: bool = False) -> SymbolInfo | None:
    """Extract a type alias declaration."""
    name_node = node.child_by_field_name("name")
    if not name_node:
        return None
    return SymbolInfo(
        name=_node_text(name_node),
        kind="type",
        line_start=node.start_point[0] + 1,
        line_end=node.end_point[0] + 1,
        is_exported=is_exported,
    )


def _extract_ts_lexical(node: Node, is_exported: bool = False) -> list[SymbolInfo]:
    """Extract symbols from a lexical declaration (const/let/var)."""
    symbols = []
    for child in node.children:
        if child.type == "variable_declarator":
            name_node = child.child_by_field_name("name")
            if not name_node:
                continue
            name = _node_text(name_node)
            value_node = child.child_by_field_name("value")
            kind = "variable"
            params: list[ParamInfo] = []
            if value_node and value_node.type == "arrow_function":
                kind = "function"
                params_node = value_node.child_by_field_name("parameters")
                if params_node:
                    params = _extract_ts_params(params_node)
            symbols.append(SymbolInfo(
                name=name,
                kind=kind,
                line_start=node.start_point[0] + 1,
                line_end=node.end_point[0] + 1,
                is_exported=is_exported,
                params=params,
            ))
    return symbols


def _extract_ts_import(node: Node) -> ImportInfo | None:
    """Extract an import statement."""
    source_node = node.child_by_field_name("source")
    if not source_node:
        # Try to find string node as source
        for child in node.children:
            if child.type == "string":
                source_node = child
                break
    if not source_node:
        return None

    source = _strip_quotes(_node_text(source_node))
    specifiers: list[str] = []
    is_default = False

    for child in node.children:
        if child.type == "import_clause":
            for clause_child in child.children:
                if clause_child.type == "identifier":
                    is_default = True
                    specifiers.append(_node_text(clause_child))
                elif clause_child.type == "named_imports":
                    for spec in clause_child.children:
                        if spec.type == "import_specifier":
                            name_node = spec.child_by_field_name("name")
                            if name_node:
                                specifiers.append(_node_text(name_node))

    return ImportInfo(source=source, specifiers=specifiers, is_default=is_default)


def _parse_typescript(root: Node) -> ParseResult:
    """Parse TypeScript/TSX AST and extract symbols and imports."""
    result = ParseResult()

    for node in root.children:
        if node.type == "import_statement":
            imp = _extract_ts_import(node)
            if imp:
                result.imports.append(imp)

        elif node.type == "export_statement":
            # export_statement wraps the actual declaration
            is_exported = True
            for child in node.children:
                if child.type == "function_declaration":
                    sym = _extract_ts_function(child, is_exported)
                    if sym:
                        # Use the export_statement's line range
                        sym.line_start = node.start_point[0] + 1
                        sym.line_end = node.end_point[0] + 1
                        result.symbols.append(sym)
                elif child.type == "class_declaration":
                    sym = _extract_ts_class(child, is_exported)
                    if sym:
                        sym.line_start = node.start_point[0] + 1
                        sym.line_end = node.end_point[0] + 1
                        result.symbols.append(sym)
                elif child.type == "interface_declaration":
                    sym = _extract_ts_interface(child, is_exported)
                    if sym:
                        sym.line_start = node.start_point[0] + 1
                        sym.line_end = node.end_point[0] + 1
                        result.symbols.append(sym)
                elif child.type == "type_alias_declaration":
                    sym = _extract_ts_type_alias(child, is_exported)
                    if sym:
                        sym.line_start = node.start_point[0] + 1
                        sym.line_end = node.end_point[0] + 1
                        result.symbols.append(sym)
                elif child.type == "lexical_declaration":
                    syms = _extract_ts_lexical(child, is_exported)
                    for sym in syms:
                        sym.line_start = node.start_point[0] + 1
                        sym.line_end = node.end_point[0] + 1
                    result.symbols.extend(syms)

        elif node.type == "function_declaration":
            sym = _extract_ts_function(node)
            if sym:
                result.symbols.append(sym)

        elif node.type == "class_declaration":
            sym = _extract_ts_class(node)
            if sym:
                result.symbols.append(sym)

        elif node.type == "interface_declaration":
            sym = _extract_ts_interface(node)
            if sym:
                result.symbols.append(sym)

        elif node.type == "type_alias_declaration":
            sym = _extract_ts_type_alias(node)
            if sym:
                result.symbols.append(sym)

        elif node.type == "lexical_declaration":
            result.symbols.extend(_extract_ts_lexical(node))

    return result


# ---------------------------------------------------------------------------
# Python parsing
# ---------------------------------------------------------------------------


def _extract_py_docstring(body_node: Node) -> str:
    """Extract docstring from the first statement of a function/class body."""
    if body_node is None:
        return ""
    for child in body_node.children:
        if child.type == "expression_statement":
            for expr_child in child.children:
                if expr_child.type == "string":
                    raw = _node_text(expr_child)
                    # Strip triple quotes or single quotes
                    for q in ('"""', "'''", '"', "'"):
                        if raw.startswith(q) and raw.endswith(q):
                            return raw[len(q):-len(q)].strip()
                    return raw
            break
        elif child.type in ("comment",):
            continue
        else:
            break
    return ""


def _extract_py_params(params_node: Node) -> list[ParamInfo]:
    """Extract parameters from a Python function's parameters node."""
    params = []
    if params_node is None:
        return params

    for child in params_node.children:
        if child.type == "identifier":
            name = _node_text(child)
            if name == "self" or name == "cls":
                continue
            params.append(ParamInfo(name=name))

        elif child.type == "typed_parameter":
            name_node = None
            type_ann = ""
            for sub in child.children:
                if sub.type == "identifier" and name_node is None:
                    name_node = sub
                elif sub.type == "type":
                    type_ann = _node_text(sub)
            if name_node:
                name = _node_text(name_node)
                if name == "self" or name == "cls":
                    continue
                params.append(ParamInfo(name=name, type_annotation=type_ann))

        elif child.type == "default_parameter":
            name_node = child.child_by_field_name("name")
            if name_node:
                name = _node_text(name_node)
                if name == "self" or name == "cls":
                    continue
                params.append(ParamInfo(
                    name=name,
                    is_optional=True,
                    has_default=True,
                ))

        elif child.type == "typed_default_parameter":
            name_node = child.child_by_field_name("name")
            type_node = child.child_by_field_name("type")
            if name_node:
                name = _node_text(name_node)
                if name == "self" or name == "cls":
                    continue
                type_ann = _node_text(type_node) if type_node else ""
                params.append(ParamInfo(
                    name=name,
                    type_annotation=type_ann,
                    is_optional=True,
                    has_default=True,
                ))

    return params


def _parse_python(root: Node) -> ParseResult:
    """Parse Python AST and extract symbols and imports."""
    result = ParseResult()

    for node in root.children:
        if node.type == "function_definition":
            name_node = node.child_by_field_name("name")
            if not name_node:
                continue
            name = _node_text(name_node)
            params_node = node.child_by_field_name("parameters")
            params = _extract_py_params(params_node)
            body_node = node.child_by_field_name("body")
            docstring = _extract_py_docstring(body_node)
            is_exported = not name.startswith("_")
            result.symbols.append(SymbolInfo(
                name=name,
                kind="function",
                line_start=node.start_point[0] + 1,
                line_end=node.end_point[0] + 1,
                is_exported=is_exported,
                params=params,
                docstring=docstring,
            ))

        elif node.type == "class_definition":
            name_node = node.child_by_field_name("name")
            if not name_node:
                continue
            name = _node_text(name_node)
            body_node = node.child_by_field_name("body")
            docstring = _extract_py_docstring(body_node)
            is_exported = not name.startswith("_")
            result.symbols.append(SymbolInfo(
                name=name,
                kind="class",
                line_start=node.start_point[0] + 1,
                line_end=node.end_point[0] + 1,
                is_exported=is_exported,
                docstring=docstring,
            ))

        elif node.type == "import_statement":
            # import os / import os, sys
            for child in node.children:
                if child.type == "dotted_name":
                    result.imports.append(ImportInfo(
                        source=_node_text(child),
                    ))

        elif node.type == "import_from_statement":
            # from X import Y
            module_node = node.child_by_field_name("module_name")
            if not module_node:
                # Try to find the module name manually
                for child in node.children:
                    if child.type == "dotted_name":
                        module_node = child
                        break
            if module_node:
                source = _node_text(module_node)
                specifiers = []
                for child in node.children:
                    if child.type == "dotted_name" and child != module_node:
                        specifiers.append(_node_text(child))
                    elif child.type == "identifier" and child != module_node:
                        # Check it's not the 'from' or 'import' keyword
                        text = _node_text(child)
                        if text not in ("from", "import"):
                            specifiers.append(text)
                result.imports.append(ImportInfo(
                    source=source,
                    specifiers=specifiers,
                ))

    return result


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------


def parse_file(source: str, language: str) -> ParseResult:
    """Parse source code and extract symbols and imports.

    Args:
        source: The source code string to parse.
        language: The language identifier ('typescript', 'tsx', 'javascript', 'python').

    Returns:
        A ParseResult containing extracted symbols and imports.
    """
    lang = _get_language(language)
    parser = Parser(lang)
    tree = parser.parse(source.encode("utf-8"))

    if language in ("typescript", "tsx", "javascript"):
        return _parse_typescript(tree.root_node)
    elif language == "python":
        return _parse_python(tree.root_node)
    else:
        raise ValueError(f"Unsupported language: {language}")
