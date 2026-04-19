from pathlib import Path

import pytest


@pytest.fixture
def tmp_project(tmp_path: Path) -> Path:
    """Create a minimal project structure for testing."""
    src = tmp_path / "src"
    src.mkdir()

    (src / "App.tsx").write_text(
        'import { useState } from "react";\n'
        'import { Button } from "./Button";\n'
        "\n"
        "interface AppProps {\n"
        "  title: string;\n"
        "  subtitle?: string;\n"
        "}\n"
        "\n"
        "export function App({ title, subtitle }: AppProps) {\n"
        "  const [count, setCount] = useState(0);\n"
        "  return <div>{title} {subtitle} {count}</div>;\n"
        "}\n"
    )

    (src / "Button.tsx").write_text(
        "interface ButtonProps {\n"
        "  label: string;\n"
        "  onClick?: () => void;\n"
        "}\n"
        "\n"
        "export function Button({ label, onClick }: ButtonProps) {\n"
        "  return <button onClick={onClick}>{label}</button>;\n"
        "}\n"
    )

    (src / "utils.py").write_text(
        "def add(a: int, b: int) -> int:\n"
        '    """Add two numbers."""\n'
        "    return a + b\n"
        "\n"
        "\n"
        "def greet(name: str, greeting: str = 'Hello') -> str:\n"
        '    """Greet someone by name."""\n'
        "    return f'{greeting}, {name}!'\n"
    )

    (tmp_path / ".gitignore").write_text("node_modules/\ndist/\n")

    nm = tmp_path / "node_modules"
    nm.mkdir()
    (nm / "package.json").write_text("{}")

    return tmp_path


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    """Return a temporary database path."""
    return tmp_path / "test.db"
