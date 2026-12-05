"""Tests for the static GitHub Pages + Pyodide web bundle."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from scripts.build_web import build_web_site

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestWebBundle(unittest.TestCase):
    """Validate static web bundle generation, zip contents, imports, and workflow."""

    def test_build_web_site_generates_required_artifacts(self) -> None:
        """build_web_site must copy frontend files and create metadata + .nojekyll."""
        with tempfile.TemporaryDirectory() as tmp:
            output_dir = Path(tmp) / "_site"
            meta = build_web_site(repo_root=REPO_ROOT, output_dir=output_dir)

            expected_files = [
                "index.html",
                "styles.css",
                "app.js",
                "worker.js",
                "os_simulator.zip",
                "build-meta.json",
                ".nojekyll",
            ]
            for filename in expected_files:
                path = output_dir / filename
                self.assertTrue(path.is_file(), f"Arquivo ausente: {filename}")

            for non_empty in expected_files[:-1]:
                self.assertGreater((output_dir / non_empty).stat().st_size, 0)

            meta_json = json.loads((output_dir / "build-meta.json").read_text(encoding="utf-8"))
            self.assertEqual(meta_json["version"], meta["version"])
            self.assertEqual(meta_json["files_count"], meta["files_count"])
            self.assertGreater(meta_json["files_count"], 0)

    def test_os_simulator_zip_contains_clean_python_sources(self) -> None:
        """os_simulator.zip must exclude bytecode caches and include core modules."""
        with tempfile.TemporaryDirectory() as tmp:
            output_dir = Path(tmp) / "_site"
            build_web_site(repo_root=REPO_ROOT, output_dir=output_dir)

            zip_path = output_dir / "os_simulator.zip"
            with zipfile.ZipFile(zip_path, "r") as archive:
                names = set(archive.namelist())

            self.assertTrue(all("__pycache__" not in name for name in names))
            self.assertTrue(all(not name.endswith((".pyc", ".pyo")) for name in names))

            required_modules = {
                "os_simulator/__init__.py",
                "os_simulator/core/simulation_kernel.py",
                "os_simulator/cli/commands.py",
                "os_simulator/security/crypto.py",
                "os_simulator/process/engine.py",
            }
            self.assertTrue(required_modules.issubset(names))

    def test_unpacked_zip_imports_and_executes_commands(self) -> None:
        """Unpacking os_simulator.zip into an isolated folder must allow clean imports."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            output_dir = tmp_path / "_site"
            build_web_site(repo_root=REPO_ROOT, output_dir=output_dir)

            unpack_dir = tmp_path / "unpacked"
            unpack_dir.mkdir()
            with zipfile.ZipFile(output_dir / "os_simulator.zip", "r") as archive:
                archive.extractall(unpack_dir)

            probe_code = (
                "from os_simulator.core.simulation_kernel import SimulationKernel\n"
                "from os_simulator.cli.commands import CommandDispatcher\n"
                "k = SimulationKernel()\n"
                "d = CommandDispatcher(k)\n"
                "r = d.execute_line('mkdir /teste_web')\n"
                "assert r.success, r.error\n"
                "print('IMPORT_OK')\n"
            )
            proc = subprocess.run(
                [sys.executable, "-c", probe_code],
                cwd=str(unpack_dir),
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("IMPORT_OK", proc.stdout)

    def test_github_pages_workflow_is_configured(self) -> None:
        """GitHub Actions workflow must build with scripts/build_web.py and deploy via v4."""
        workflow_path = REPO_ROOT / ".github" / "workflows" / "deploy-pages.yml"
        self.assertTrue(workflow_path.is_file())
        content = workflow_path.read_text(encoding="utf-8")
        self.assertIn("scripts/build_web.py", content)
        self.assertIn("actions/deploy-pages@v4", content)
        self.assertIn("actions/upload-pages-artifact@v3", content)


if __name__ == "__main__":
    unittest.main()
