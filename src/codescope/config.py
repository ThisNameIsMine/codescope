from dataclasses import dataclass, field
from pathlib import Path


# All project indexes live under this directory
DATA_DIR = Path(__file__).resolve().parent.parent.parent / ".codescope"


@dataclass
class Config:
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 1536
    supported_extensions: dict[str, str] = field(default_factory=lambda: {
        ".ts": "typescript",
        ".tsx": "typescript",
        ".js": "javascript",
        ".jsx": "javascript",
        ".py": "python",
    })
    skip_dirs: set[str] = field(default_factory=lambda: {
        "node_modules", "dist", "build", ".next", "__pycache__",
        ".git", ".venv", "venv", ".env", "coverage", ".turbo",
    })
    embedding_batch_size: int = 100

    @staticmethod
    def db_path_for_project(project_name: str) -> Path:
        return DATA_DIR / project_name / "index.db"

    @staticmethod
    def list_projects() -> list[dict]:
        """List all indexed projects with their DB paths."""
        if not DATA_DIR.exists():
            return []
        projects = []
        for d in sorted(DATA_DIR.iterdir()):
            db_file = d / "index.db"
            if d.is_dir() and db_file.exists():
                projects.append({"name": d.name, "db_path": db_file})
        return projects
