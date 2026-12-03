"""Standalone entrypoint for OS Simulator CLI and Windows PyInstaller bundle."""

from __future__ import annotations

from pathlib import Path
import sys

_HELP_TEXT = (
    "Uso: os_simulator [--help | -h] [--version | -v]\n"
    "\n"
    "Inicia o shell interativo do OS Simulator (Ubuntu Linux simulado sobre Windows 11).\n"
    "\n"
    "Opções:\n"
    "  -h, --help     Exibe esta mensagem de ajuda e encerra.\n"
    "  -v, --version  Exibe a versão do OS Simulator e encerra.\n"
)


def configure_stdio_utf8() -> None:
    """Reconfigure standard streams to UTF-8 with replacement on encoding errors."""
    for stream in (sys.stdout, sys.stderr, sys.stdin):
        if stream is None or not hasattr(stream, "reconfigure"):
            continue
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            pass


def ensure_repo_on_sys_path() -> None:
    """Add repository root to sys.path when running outside a frozen bundle."""
    if getattr(sys, "frozen", False):
        return
    repo_root = str(Path(__file__).resolve().parent)
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)


def _get_version() -> str:
    """Resolve package version from os_simulator with a clean fallback."""
    ensure_repo_on_sys_path()
    try:
        from os_simulator import __version__

        return str(__version__)
    except ImportError:
        return "0.2.0"


def main(argv: list[str] | None = None) -> int:
    """Parse launcher arguments and start the OS Simulator interactive shell."""
    configure_stdio_utf8()
    args = sys.argv[1:] if argv is None else list(argv)

    if len(args) == 1 and args[0] in ("--help", "-h"):
        sys.stdout.write(_HELP_TEXT)
        return 0

    if len(args) == 1 and args[0] in ("--version", "-v"):
        sys.stdout.write(f"OS Simulator v{_get_version()}\n")
        return 0

    if args:
        sys.stderr.write(
            f"Erro: argumento desconhecido '{args[0]}'. Use --help para ver as opções disponíveis.\n"
        )
        return 2

    ensure_repo_on_sys_path()
    from os_simulator.cli.shell import main as shell_main

    try:
        shell_main()
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
