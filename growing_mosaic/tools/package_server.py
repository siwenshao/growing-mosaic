"""Small source-only archive for a cluster without the shared project mount."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

project = Path(__file__).resolve().parents[2]
target = project / "growing_mosaic" / "server.zip"
with ZipFile(target, "w", compression=ZIP_DEFLATED) as archive:
    for directory in ("growing_mosaic", "growing_mosaic_feasibility"):
        for path in sorted((project / directory).rglob("*")):
            if not path.is_file() or any(part in (".venv", "__pycache__", "credits", "reports") for part in path.parts):
                continue
            if path.suffix in (".py", ".sh", ".md", ".txt") or path.parent.name == "hosts":
                archive.write(path, path.relative_to(project))
print(target)
