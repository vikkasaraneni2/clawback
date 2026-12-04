"""Check prerequisites without printing secrets or contacting any provider."""

import importlib.metadata as metadata
import json
import os
import platform
import shutil
import subprocess


def main():
    versions = {}
    for name in [
        "fastapi",
        "uvicorn",
        "python-multipart",
        "pydantic",
        "PyMuPDF",
        "pytesseract",
        "pillow",
        "anthropic",
        "openai",
    ]:
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = None
    tesseract = shutil.which("tesseract")
    result = {
        "python": platform.python_version(),
        "platform": platform.system(),
        "packages": versions,
        "tesseract": subprocess.run([tesseract, "--version"], capture_output=True, text=True).stdout.splitlines()[0]
        if tesseract
        else None,
        "provider_key_present": bool(os.environ.get("OPENAI_API_KEY") or os.environ.get("ANTHROPIC_API_KEY")),
        "live_model_test": "not run by this check",
    }
    print(json.dumps(result, indent=2))
    core = ["fastapi", "uvicorn", "python-multipart", "pydantic", "PyMuPDF", "pytesseract", "pillow"]
    return 0 if tesseract and all(versions[k] for k in core) else 1


if __name__ == "__main__":
    raise SystemExit(main())
