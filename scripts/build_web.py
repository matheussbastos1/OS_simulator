"""Static web bundle builder for GitHub Pages + Pyodide deployment."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import zipfile
from pathlib import Path
from typing import Any, Dict

_EXCLUDED_DIR_NAMES = {"__pycache__", ".pytest_cache"}
_EXCLUDED_SUFFIXES = {".pyc", ".pyo"}
_REQUIRED_ARTIFACTS = (
    "index.html",
    "styles.css",
    "app.js",
    "worker.js",
    "os_simulator.zip",
    "build-meta.json",
)


def read_version(repo_root: Path) -> str:
    """Read __version__ from os_simulator/__init__.py with a safe fallback."""
    init_file = repo_root / "os_simulator" / "__init__.py"
    if not init_file.is_file():
        return "0.2.0"

    content = init_file.read_text(encoding="utf-8")
    match = re.search(r'^__version__\s*=\s*["\']([^"\']+)["\']', content, re.MULTILINE)
    return match.group(1) if match else "0.2.0"


def build_package_zip(source_dir: Path, zip_path: Path) -> int:
    """Pack pure Python sources from os_simulator/ into a deterministic zip archive."""
    if not source_dir.is_dir():
        raise FileNotFoundError(f"Diretório de código-fonte não encontrado: {source_dir}")

    parent_dir = source_dir.parent
    py_files = sorted(
        path
        for path in source_dir.rglob("*.py")
        if path.is_file()
        and not any(part in _EXCLUDED_DIR_NAMES for part in path.parts)
        and path.suffix not in _EXCLUDED_SUFFIXES
    )

    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, mode="w", compression=zipfile.ZIP_DEFLATED) as archive:
        for file_path in py_files:
            arcname = file_path.relative_to(parent_dir).as_posix()
            info = zipfile.ZipInfo(filename=arcname, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, file_path.read_bytes())

    return len(py_files)


def _copy_web_assets(web_dir: Path, output_dir: Path) -> None:
    """Copy static frontend files from web/ into output_dir."""
    for item in sorted(web_dir.iterdir()):
        target = output_dir / item.name
        if item.is_dir():
            shutil.copytree(item, target)
        else:
            shutil.copy2(item, target)


def _validate_artifacts(output_dir: Path) -> None:
    """Ensure all required static site artifacts exist and are non-empty."""
    for artifact_name in _REQUIRED_ARTIFACTS:
        artifact_path = output_dir / artifact_name
        if not artifact_path.is_file() or artifact_path.stat().st_size <= 0:
            raise RuntimeError(f"Artefato obrigatório ausente ou vazio: {artifact_path}")


def build_web_site(repo_root: Path, output_dir: Path) -> Dict[str, Any]:
    """Build the complete static site bundle for GitHub Pages + Pyodide."""
    resolved_root = repo_root.resolve()
    resolved_output = output_dir.resolve()
    web_dir = resolved_root / "web"
    source_dir = resolved_root / "os_simulator"

    if not web_dir.is_dir():
        raise FileNotFoundError(f"Diretório frontend não encontrado: {web_dir}")
    if not source_dir.is_dir():
        raise FileNotFoundError(f"Diretório do simulador não encontrado: {source_dir}")

    if resolved_output.exists():
        shutil.rmtree(resolved_output)
    resolved_output.mkdir(parents=True, exist_ok=True)

    _copy_web_assets(web_dir, resolved_output)

    zip_path = resolved_output / "os_simulator.zip"
    files_count = build_package_zip(source_dir, zip_path)
    version = read_version(resolved_root)

    meta: Dict[str, Any] = {
        "version": version,
        "files_count": files_count,
    }
    (resolved_output / "build-meta.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (resolved_output / ".nojekyll").write_text("", encoding="utf-8")

    _validate_artifacts(resolved_output)

    zip_kb = zip_path.stat().st_size / 1024.0
    print(
        f"[build_web.py] Site gerado em '{resolved_output}' "
        f"(versão {version}, {files_count} arquivos Python, pacote {zip_kb:.1f} KB)."
    )
    return meta


def main() -> int:
    """Parse CLI arguments and run the static web bundle build."""
    parser = argparse.ArgumentParser(
        description="Gera o pacote estático do OS Simulator para GitHub Pages + Pyodide."
    )
    parser.add_argument(
        "--output",
        default="_site",
        help="Diretório de saída do site estático (padrão: _site).",
    )
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    output_path = Path(args.output)
    if not output_path.is_absolute():
        output_path = repo_root / output_path

    build_web_site(repo_root=repo_root, output_dir=output_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
