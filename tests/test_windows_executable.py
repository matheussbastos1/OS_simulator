"""Automated unit, contract, and isolated E2E tests for Windows executable packaging."""

from __future__ import annotations

import io
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import launcher

REPO_ROOT = Path(__file__).resolve().parent.parent
BUILD_SCRIPT = REPO_ROOT / "build.ps1"
EXE_PATH = REPO_ROOT / "dist" / "os_simulator.exe"


class _DummyReconfigureStream:
    """Minimal stream stub recording reconfigure calls or raising configured errors."""

    def __init__(self, error: Exception | None = None) -> None:
        self.calls: list[tuple[str, str]] = []
        self.error = error

    def reconfigure(self, *, encoding: str, errors: str) -> None:
        if self.error is not None:
            raise self.error
        self.calls.append((encoding, errors))


class _NoReconfigureStream:
    """Stream stub without a reconfigure attribute."""


class TestLauncherUnit(unittest.TestCase):
    """Unit tests for launcher.py achieving full line and branch coverage."""

    def test_fl04_rn04_configure_stdio_utf8_handles_valid_missing_and_failing_streams(self) -> None:
        # spec: RN-04, FL-04
        ok_out = _DummyReconfigureStream()
        err_stream = _DummyReconfigureStream(error=OSError("unsupported"))
        in_stream = _DummyReconfigureStream(error=ValueError("closed"))

        with (
            patch.object(sys, "stdout", ok_out),
            patch.object(sys, "stderr", err_stream),
            patch.object(sys, "stdin", in_stream),
        ):
            launcher.configure_stdio_utf8()

        self.assertEqual(ok_out.calls, [("utf-8", "replace")])

        with (
            patch.object(sys, "stdout", None),
            patch.object(sys, "stderr", _NoReconfigureStream()),
            patch.object(sys, "stdin", io.StringIO()),
        ):
            launcher.configure_stdio_utf8()

    def test_rn05_ensure_repo_on_sys_path_script_and_frozen_modes(self) -> None:
        # spec: RN-05
        repo_str = str(REPO_ROOT)
        filtered = [p for p in sys.path if p != repo_str]
        with (
            patch.object(sys, "path", filtered),
            patch.object(sys, "frozen", False, create=True),
        ):
            launcher.ensure_repo_on_sys_path()
            self.assertIn(repo_str, sys.path)
            count_before = sys.path.count(repo_str)
            launcher.ensure_repo_on_sys_path()
            self.assertEqual(sys.path.count(repo_str), count_before)

        frozen_path: list[str] = []
        with (
            patch.object(sys, "path", frozen_path),
            patch.object(sys, "frozen", True, create=True),
        ):
            launcher.ensure_repo_on_sys_path()
            self.assertEqual(frozen_path, [])

    def test_fl02_ce01_cs01_launcher_help_and_version_flags(self) -> None:
        # spec: CE-01, CE-06, FL-02, CS-01
        for flag in ("--help", "-h"):
            buf = io.StringIO()
            with (
                patch.object(sys, "stdout", buf),
                patch("os_simulator.cli.shell.main") as mock_shell,
            ):
                rc = launcher.main([flag])
            self.assertEqual(rc, 0)
            self.assertIn("Uso: os_simulator", buf.getvalue())
            mock_shell.assert_not_called()

        for flag in ("--version", "-v"):
            buf = io.StringIO()
            with (
                patch.object(sys, "stdout", buf),
                patch("os_simulator.cli.shell.main") as mock_shell,
            ):
                rc = launcher.main([flag])
            self.assertEqual(rc, 0)
            self.assertIn("OS Simulator v", buf.getvalue())
            mock_shell.assert_not_called()

        fallback_buf = io.StringIO()
        with (
            patch.object(sys, "stdout", fallback_buf),
            patch.dict(sys.modules, {"os_simulator": None}),
        ):
            rc = launcher.main(["--version"])
        self.assertEqual(rc, 0)
        self.assertIn("OS Simulator v0.2.0", fallback_buf.getvalue())

    def test_fl03_ce01_cs02_launcher_rejects_invalid_and_unexpected_arguments(self) -> None:
        # spec: CE-01, FL-03, CS-02
        for bad_argv in (["--opcao-invalida"], ["posicional"], ["--help", "extra"]):
            err_buf = io.StringIO()
            with (
                patch.object(sys, "stderr", err_buf),
                patch("os_simulator.cli.shell.main") as mock_shell,
            ):
                rc = launcher.main(bad_argv)
            self.assertEqual(rc, 2)
            text = err_buf.getvalue()
            self.assertTrue(text.startswith("Erro:"))
            self.assertIn("Use --help para ver as opções disponíveis.", text)
            mock_shell.assert_not_called()

    def test_fl01_fl04_ce06_launcher_starts_shell_and_handles_keyboard_interrupt(self) -> None:
        # spec: CE-06, RN-04, RN-05, FL-01, FL-04, CS-01
        with patch("os_simulator.cli.shell.main") as mock_shell:
            rc = launcher.main([])
        self.assertEqual(rc, 0)
        mock_shell.assert_called_once_with()

        with patch("os_simulator.cli.shell.main", side_effect=KeyboardInterrupt):
            rc_interrupt = launcher.main([])
        self.assertEqual(rc_interrupt, 0)

        with (
            patch.object(sys, "argv", [str(REPO_ROOT / "launcher.py")]),
            patch("os_simulator.cli.shell.main") as mock_shell_main,
            self.assertRaises(SystemExit) as exit_ctx,
        ):
            runpy.run_path(str(REPO_ROOT / "launcher.py"), run_name="__main__")
        self.assertEqual(exit_ctx.exception.code, 0)
        mock_shell_main.assert_called_once_with()

    def test_rn05_launcher_runs_from_external_working_directory(self) -> None:
        # spec: CE-01, RN-05, CS-01
        with tempfile.TemporaryDirectory() as tmp_dir:
            proc = subprocess.run(
                [sys.executable, str(REPO_ROOT / "launcher.py"), "--version"],
                cwd=tmp_dir,
                text=True,
                capture_output=True,
                encoding="utf-8",
                check=False,
            )
        self.assertEqual(proc.returncode, 0)
        self.assertIn("OS Simulator v", proc.stdout)


class TestBuildScriptContract(unittest.TestCase):
    """Contract and hygiene tests for build.ps1 and repository layout."""

    @staticmethod
    def _create_fake_python(bin_dir: Path, *, has_deps: bool, create_exe: bool = True) -> None:
        script_lines = [
            "@echo off",
            "setlocal",
            'if "%1"=="-c" (',
            f"    exit /b {0 if has_deps else 1}",
            ")",
            'if "%1"=="-m" if "%2"=="pip" (',
            "    exit /b 0",
            ")",
            'if "%1"=="-m" if "%2"=="PyInstaller" (',
            '    set "DISTPATH=dist"',
            "    :loop",
            '    if "%~1"=="" goto after',
            '    if "%~1"=="--distpath" (',
            '        set "DISTPATH=%~2"',
            "        shift",
            "    )",
            "    shift",
            "    goto loop",
            "    :after",
            '    if not exist "%DISTPATH%" mkdir "%DISTPATH%"',
            '    if not exist "build" mkdir "build"',
            '    echo # spec > "build\\os_simulator.spec"',
        ]
        if create_exe:
            script_lines.append('    echo EXE_PAYLOAD > "%DISTPATH%\\os_simulator.exe"')
        script_lines.extend(["    exit /b 0", ")", "exit /b 1"])
        (bin_dir / "python.cmd").write_text("\r\n".join(script_lines) + "\r\n", encoding="ascii")

    def test_fl05_ce03_ce04_ce05_rn01_rn03_cs03_build_contract_and_success_flow(self) -> None:
        # spec: CE-03, CE-04, CE-05, RN-01, RN-03, FL-05, CS-03
        self.assertTrue(BUILD_SCRIPT.is_file())
        content = BUILD_SCRIPT.read_text(encoding="utf-8")
        for required_flag in (
            "--onefile",
            "--console",
            "--name os_simulator",
            "--specpath build",
            "--paths .",
            "--collect-all cryptography",
            "--hidden-import _cffi_backend",
            "launcher.py",
        ):
            self.assertIn(required_flag, content)

        req_text = (REPO_ROOT / "requirements.txt").read_text(encoding="utf-8")
        self.assertIn("cryptography>=42.0.0", req_text)

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            shutil.copy2(BUILD_SCRIPT, tmp_path / "build.ps1")
            (tmp_path / "requirements.txt").write_text("cryptography>=42.0.0\n", encoding="utf-8")
            (tmp_path / "launcher.py").write_text("def main(): return 0\n", encoding="utf-8")
            fake_bin = tmp_path / "fake_bin"
            fake_bin.mkdir()
            self._create_fake_python(fake_bin, has_deps=True, create_exe=True)

            env = os.environ.copy()
            env["PATH"] = f"{fake_bin}{os.pathsep}{env.get('PATH', '')}"

            proc = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(tmp_path / "build.ps1"),
                    "-SkipDependencyInstall",
                    "-OutputDir",
                    "out_bin",
                ],
                cwd=tmp_path,
                env=env,
                text=True,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr + proc.stdout)
            self.assertIn("[build.ps1] Executável gerado com sucesso:", proc.stdout)
            self.assertTrue((tmp_path / "out_bin" / "os_simulator.exe").is_file())
            self.assertFalse(list(tmp_path.glob("*.spec")))

    def test_fl06_ce03_ce04_ce05_cs04_build_rejects_invalid_inputs_and_missing_prereqs(self) -> None:
        # spec: CE-03, CE-04, CE-05, CE-06, FL-06, CS-04
        proc_empty_out = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(BUILD_SCRIPT),
                "-OutputDir",
                "   ",
            ],
            cwd=REPO_ROOT,
            text=True,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        self.assertNotEqual(proc_empty_out.returncode, 0)
        self.assertIn("[build.ps1] Erro:", proc_empty_out.stderr)

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            shutil.copy2(BUILD_SCRIPT, tmp_path / "build.ps1")

            proc_no_req = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(tmp_path / "build.ps1"),
                    "-SkipDependencyInstall",
                ],
                cwd=tmp_path,
                text=True,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertNotEqual(proc_no_req.returncode, 0)
            self.assertIn("requirements.txt", proc_no_req.stderr)

            (tmp_path / "requirements.txt").write_text("cryptography>=42.0.0\n", encoding="utf-8")
            (tmp_path / "launcher.py").write_text("def main(): return 0\n", encoding="utf-8")
            fake_bin = tmp_path / "fake_bin"
            fake_bin.mkdir()
            self._create_fake_python(fake_bin, has_deps=False)

            env = os.environ.copy()
            env["PATH"] = f"{fake_bin}{os.pathsep}{env.get('PATH', '')}"

            proc_no_deps = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(tmp_path / "build.ps1"),
                    "-SkipDependencyInstall",
                ],
                cwd=tmp_path,
                env=env,
                text=True,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertNotEqual(proc_no_deps.returncode, 0)
            self.assertIn("[build.ps1] Erro:", proc_no_deps.stderr)

    def test_rn03_rn06_rn08_repo_hygiene_and_architecture_preservation(self) -> None:
        # spec: RN-03, RN-06, RN-08
        self.assertTrue(EXE_PATH.is_file(), "Execute .\\build.ps1 antes de rodar os testes E2E.")
        self.assertGreater(EXE_PATH.stat().st_size, 0)
        self.assertEqual(list(REPO_ROOT.glob("*.spec")), [])

        gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
        for entry in ("build/", "dist/", "*.spec"):
            self.assertIn(entry, gitignore)

        diff_proc = subprocess.run(
            ["git", "diff", "--", "os_simulator/"],
            cwd=REPO_ROOT,
            text=True,
            capture_output=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(diff_proc.returncode, 0)
        self.assertEqual(diff_proc.stdout.strip(), "")

        readme_text = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        build_doc = (REPO_ROOT / "docs" / "BUILD_WINDOWS.md").read_text(encoding="utf-8")
        for doc_text in (readme_text, build_doc):
            self.assertIn("build.ps1", doc_text)
            self.assertIn("os_simulator.exe", doc_text)
            self.assertNotIn("file:///", doc_text)
            self.assertNotIn(":\\Users\\", doc_text)


class TestWindowsExecutableE2E(unittest.TestCase):
    """End-to-end tests running the compiled os_simulator.exe in an isolated temp folder."""

    @staticmethod
    def _run_isolated_exe(
        commands: list[str] | None = None,
        args: list[str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        if not EXE_PATH.is_file():
            raise AssertionError(f"Executável não encontrado em {EXE_PATH}. Execute .\\build.ps1 primeiro.")

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            isolated_exe = tmp_path / "os_simulator.exe"
            shutil.copy2(EXE_PATH, isolated_exe)

            env = {
                k: v
                for k, v in os.environ.items()
                if k.upper() not in ("PYTHONPATH", "PYTHONHOME")
            }

            stdin_data = "\n".join(commands) + "\n" if commands is not None else None
            return subprocess.run(
                [str(isolated_exe), *(args or [])],
                input=stdin_data,
                cwd=tmp_path,
                env=env,
                text=True,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
                check=False,
            )

    def test_fl07_ce01_ce02_rn01_rn02_rn04_cs01_cs02_isolated_startup_unicode_and_cli_args(self) -> None:
        # spec: CE-01, CE-02, RN-01, RN-02, RN-04, FL-07, CS-01, CS-02
        res_ok = self._run_isolated_exe(
            commands=[
                "mkdir /a",
                "comando_invalido_xyz",
                "tree",
                "exit",
            ]
        )
        self.assertEqual(res_ok.returncode, 0, msg=res_ok.stderr)
        self.assertIn("Iniciando OS Simulator (Ubuntu Linux sobre Windows 11)...", res_ok.stdout)
        self.assertIn("└── a/ [DIR]", res_ok.stdout)
        self.assertIn("Comando não reconhecido: 'comando_invalido_xyz'", res_ok.stdout)
        self.assertIn("Encerrando OS Simulator. Até logo!", res_ok.stdout)

        res_bad_arg = self._run_isolated_exe(args=["--foo"])
        self.assertEqual(res_bad_arg.returncode, 2)
        self.assertIn("Erro:", res_bad_arg.stderr)
        self.assertIn("--help", res_bad_arg.stderr)

    def test_fl08_ce02_rn07_cs01_filesystem_io_ssd_and_raid_e2e(self) -> None:
        # spec: CE-02, RN-07, FL-08, CS-01
        res = self._run_isolated_exe(
            commands=[
                "mkdir /app",
                "create /app/dados.txt --size 1KB",
                'write_file /app/dados.txt "conteudo teste"',
                "read_file /app/dados.txt",
                "tree",
                "fs_status",
                "io_status",
                "io_scheduler --set sstf",
                "io_benchmark --queue 98,183,37,122,14 --head 53",
                "ssd_status",
                "raid_status",
                "raid_fail --disk 1",
                "raid_rebuild --disk 1",
                "exit",
            ]
        )
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        for expected in (
            "Diretório criado com sucesso: /app",
            "[write_file] Arquivo gravado com sucesso: /app/dados.txt",
            "conteudo teste",
            "└── dados.txt (14 B) [ARQ]",
            "DIAGNÓSTICO DO SISTEMA DE ARQUIVOS",
            "DIAGNÓSTICO DO SUBSISTEMA DE E/S",
            "Escalonador de disco alterado com sucesso para: SSTF",
            "Melhor Desempenho         : SSTF com 208 trilhas percorridas",
            "DIAGNÓSTICO DE WEAR LEVELING DO SSD",
            "DIAGNÓSTICO DO ARRANJO RAID 5",
            "Falha física injetada com sucesso no Disco #01.",
            "Estado atual do arranjo: DEGRADED",
            "Reconstrução dos dados do Disco #01 concluída com sucesso.",
            "Estado atual do arranjo: OPTIMAL",
            "Encerrando OS Simulator. Até logo!",
        ):
            self.assertIn(expected, res.stdout)

    def test_fl09_ce02_ce07_rn01_rn07_cs01_security_acl_and_aes_gcm_e2e(self) -> None:
        # spec: CE-02, CE-07, RN-01, RN-07, FL-09, CS-01
        res = self._run_isolated_exe(
            commands=[
                "mkdir /cofre",
                'write_file /cofre/segredo.txt "Segredo AES256"',
                "useradd alice --group users --password senha123",
                "chmod 750 /cofre/segredo.txt",
                "encrypt_file /cofre/segredo.txt --key ChaveForte123",
                "decrypt_file /cofre/segredo.txt --key ChaveErrada",
                "decrypt_file /cofre/segredo.txt --key ChaveForte123",
                "read_file /cofre/segredo.txt",
                "integrity_check --register /cofre/segredo.txt",
                "antivirus_scan /cofre",
                "login --user alice --password senha123",
                "whoami",
                "read_file /cofre/segredo.txt",
                "logout",
                "audit_log --limit 10",
                "exit",
            ]
        )
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        for expected in (
            "Usuário 'alice' criado com sucesso.",
            "Permissões de '/cofre/segredo.txt' alteradas para 750.",
            "[encrypt_file] Arquivo criptografado com sucesso: /cofre/segredo.txt",
            "AES-256-GCM (Autenticado)",
            "Erro:",
            "[decrypt_file] Arquivo '/cofre/segredo.txt' descriptografado com sucesso (14 bytes restaurados).",
            "Segredo AES256",
            "Linha de base de integridade registrada para '/cofre/segredo.txt'",
            "RELATÓRIO DO ANTIVÍRUS E INTEGRIDADE",
            "Autenticado com sucesso.",
            "Anel de Privilégio   : MODO_USUARIO (Anel 3)",
            "[NEGADO]: O usuário 'alice' não possui permissão de leitura no objeto '/cofre/segredo.txt'.",
            "ACCESS_DENIED",
            "Encerrando OS Simulator. Até logo!",
        ):
            self.assertIn(expected, res.stdout)

    def test_fl10_ce02_rn07_cs01_memory_processes_and_concurrency_e2e(self) -> None:
        # spec: CE-02, RN-07, FL-10, CS-01
        res = self._run_isolated_exe(
            commands=[
                "create_process --name KernelDrv1 --size 512KB --type critical",
                "create_process --name KernelDrv2 --size 256KB --type critical",
                "terminate_process --name KernelDrv1",
                "memory_compact --reserved",
                "create_process --name AppWeb --size 8KB --type normal",
                'execute_step --process AppWeb --instruction "LOAD Página 0"',
                "page_table --process AppWeb",
                "memory_map",
                "memory_status",
                "sched_config --quantum 2",
                "create_process --name Worker1 --size 4KB --type normal --priority 1 --burst 4",
                "sched_run --max-ms 20",
                "mutex_demo --scenario buffer_video --quantum 2",
                "deadlock_check",
                "sim_metrics",
                "sim_timeline --gantt",
                "exit",
            ]
        )
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        for expected in (
            "[create_process] Processo crítico criado com sucesso.",
            "ÁREA DE MEMÓRIA RESERVADA APÓS COMPACTAÇÃO DESLIZANTE",
            "Fragmentação Externa        : 0 KB",
            "[create_process] Processo comum criado com sucesso.",
            "[EXECUÇÃO DE INSTRUÇÃO E ACESSO À MEMÓRIA]",
            "TABELA DE PÁGINAS — PROCESSO 'AppWeb'",
            "MAPA GERAL DA MEMÓRIA FÍSICA SIMULADA",
            "DIAGNÓSTICO DA ÁREA DE MEMÓRIA DINÂMICA",
            "[sched_config] Configuração do escalonador atualizada com sucesso.",
            "[sched_run] Execução da simulação finalizada.",
            "DEMONSTRAÇÃO DE CONCORRÊNCIA E MUTEX — BUFFER_VIDEO",
            "Exclusão Mútua       : SIM (seções críticas disjuntas, zero condição de corrida)",
            "Status              : SAUDÁVEL (Nenhum deadlock ou estagnação detectada)",
            "RELATÓRIO DE MÉTRICAS DE EXECUÇÃO E ESCALONAMENTO",
            "DIAGRAMA DE GANTT DA CPU",
            "Encerrando OS Simulator. Até logo!",
        ):
            self.assertIn(expected, res.stdout)


if __name__ == "__main__":
    unittest.main()
