"""Build a source-only release ZIP with an integrity manifest."""

from pathlib import Path
import argparse
import hashlib
import json
import zipfile

ROOT = Path(__file__).resolve().parents[1]
TOP = {
    "00_START_HERE.html",
    "01_STRATEGY_AND_DESIGN.md",
    "02_VALIDATION_REPORT.md",
    "03_TAKEOVER_GUIDE.md",
    "README.md",
    "START_LOCAL.sh",
    "Makefile",
    "Dockerfile",
    "requirements.txt",
    "requirements-model.txt",
    "requirements-dev.txt",
    "pyproject.toml",
    "package.json",
    ".env.example",
    ".gitignore",
    ".dockerignore",
}
FOLDERS = {"clawback", "docs", "redteam", "samples", "scripts", "tests", "validation"}
EXCLUDED = {"__pycache__", ".pytest_cache", ".ruff_cache", ".venv", "node_modules"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    destination = Path(args.output).resolve()
    files = []
    for p in sorted(ROOT.rglob("*")):
        if not p.is_file() or p.is_symlink():
            continue
        relative = p.relative_to(ROOT)
        if any(x in EXCLUDED for x in relative.parts) or p.suffix == ".pyc":
            continue
        if len(relative.parts) == 1 and relative.name not in TOP:
            continue
        if len(relative.parts) > 1 and relative.parts[0] not in FOLDERS:
            continue
        if p == destination or p.name == ".env":
            continue
        files.append((relative.as_posix(), p.read_bytes()))
    manifest = "\n".join(hashlib.sha256(data).hexdigest() + "  " + name for name, data in files) + "\n"
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, data in files:
            info = zipfile.ZipInfo("Clawback/" + name)
            info.date_time = (2026, 12, 3, 12, 0, 0)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (0o100755 if name == "START_LOCAL.sh" else 0o100644) << 16
            archive.writestr(info, data)
        archive.writestr("Clawback/MANIFEST.sha256", manifest)
    with zipfile.ZipFile(destination) as archive:
        assert archive.testzip() is None
        for line in manifest.splitlines():
            digest, name = line.split("  ", 1)
            assert hashlib.sha256(archive.read("Clawback/" + name)).hexdigest() == digest
    print(
        json.dumps(
            {
                "file": str(destination),
                "source_files": len(files),
                "bytes": destination.stat().st_size,
                "sha256": hashlib.sha256(destination.read_bytes()).hexdigest(),
                "integrity": "verified",
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
