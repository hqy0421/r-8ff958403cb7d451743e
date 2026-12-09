import ast
import hashlib
import json
import shutil
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
PARTS = ("lab", "analysis", "capture", "evidence", "release", "specimen", "desk")
STAGE = ROOT / "dist"
EXTENSIONS = {".py", ".js", ".html", ".css"}


def build():
    source_files = [
        file for part in PARTS for file in sorted((ROOT / part).iterdir())
        if file.is_file() and file.suffix in EXTENSIONS
    ]
    manifest = {}
    for source in source_files:
        content = source.read_bytes()
        if source.suffix == ".py":
            ast.parse(content, filename=str(source))
            compile(content, str(source), "exec")
        if source.suffix == ".js":
            subprocess.run(["node", "--check", str(source)], check=True)
        relative = source.relative_to(ROOT)
        output = STAGE / relative
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(content)
        manifest[relative.as_posix()] = hashlib.sha256(content).hexdigest()
    for name in ("package.json", "package-lock.json"):
        shutil.copyfile(ROOT / name, STAGE / name)
    shutil.copytree(ROOT / "samples", STAGE / "samples", dirs_exist_ok=True)
    (STAGE / "manifest.json").write_text(
        json.dumps({"files": manifest}, indent=2) + "\n", encoding="utf-8",
    )
    print(f"Built {len(manifest)} application modules and page assets in {STAGE}")


if __name__ == "__main__":
    build()
