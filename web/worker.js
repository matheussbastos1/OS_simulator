/* Web Worker responsável por executar o OS Simulator em Pyodide (WebAssembly). */

const PYODIDE_VERSION = "0.27.5";
const PYODIDE_BASE = `https://cdn.jsdelivr.net/pyodide/v${PYODIDE_VERSION}/full/`;

importScripts(`${PYODIDE_BASE}pyodide.js`);

let pyodide = null;
let initialized = false;

const BOOTSTRAP_PYTHON = `
import hashlib
import json
import sys
import traceback

if "." not in sys.path:
    sys.path.insert(0, ".")

if not hasattr(hashlib, "pbkdf2_hmac"):
    from cryptography.hazmat.primitives import hashes as _crypto_hashes
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC as _PBKDF2HMAC

    _PBKDF2_ALGOS = {
        "sha1": _crypto_hashes.SHA1,
        "sha224": _crypto_hashes.SHA224,
        "sha256": _crypto_hashes.SHA256,
        "sha384": _crypto_hashes.SHA384,
        "sha512": _crypto_hashes.SHA512,
    }

    def _pbkdf2_hmac(hash_name, password, salt, iterations, dklen=None):
        algo_cls = _PBKDF2_ALGOS.get(str(hash_name).lower())
        if algo_cls is None:
            raise ValueError(f"unsupported hash type {hash_name}")
        algo = algo_cls()
        length = algo.digest_size if dklen is None else int(dklen)
        kdf = _PBKDF2HMAC(
            algorithm=algo,
            length=length,
            salt=bytes(salt),
            iterations=int(iterations),
        )
        return kdf.derive(bytes(password))

    hashlib.pbkdf2_hmac = _pbkdf2_hmac

from os_simulator import __version__
from os_simulator.cli.commands import CommandDispatcher
from os_simulator.core.simulation_kernel import SimulationKernel


class _WebSession:
    """Mantém o kernel de simulação e despachante CLI em sessão isolada no navegador."""

    def __init__(self) -> None:
        self.kernel = SimulationKernel()
        self.dispatcher = CommandDispatcher(self.kernel)

    def snapshot(self) -> dict:
        return {
            "prompt": self.kernel.get_prompt(),
            "user": self.kernel.context.username,
            "cwd": self.kernel.context.cwd,
            "tick": int(self.kernel.clock.now_ms),
            "version": str(__version__),
        }

    def execute(self, line: str) -> str:
        trimmed = (line or "").strip()
        if not trimmed:
            payload = {
                "success": True,
                "output": "",
                "error": "",
                "cleared": False,
                "exited": False,
            }
            payload.update(self.snapshot())
            return json.dumps(payload, ensure_ascii=False)

        lowered = trimmed.lower()
        if lowered in ("clear", "cls"):
            payload = {
                "success": True,
                "output": "",
                "error": "",
                "cleared": True,
                "exited": False,
            }
            payload.update(self.snapshot())
            return json.dumps(payload, ensure_ascii=False)

        if lowered in ("exit", "quit"):
            payload = {
                "success": True,
                "output": "Sessão encerrada. Clique em 'Reiniciar Kernel' ou digite qualquer comando para continuar.",
                "error": "",
                "cleared": False,
                "exited": True,
            }
            payload.update(self.snapshot())
            return json.dumps(payload, ensure_ascii=False)

        try:
            result = self.dispatcher.execute_line(trimmed)
            payload = {
                "success": bool(result.success),
                "output": result.output or "",
                "error": result.error or "",
                "cleared": False,
                "exited": False,
            }
        except Exception as exc:
            payload = {
                "success": False,
                "output": "",
                "error": f"Erro interno ao executar comando: {exc}",
                "cleared": False,
                "exited": False,
            }

        payload.update(self.snapshot())
        return json.dumps(payload, ensure_ascii=False)

    def reset(self) -> str:
        self.kernel = SimulationKernel()
        self.dispatcher = CommandDispatcher(self.kernel)
        return json.dumps(self.snapshot(), ensure_ascii=False)


_session = _WebSession()
_initial_state = json.dumps(_session.snapshot(), ensure_ascii=False)
`;

function postStatus(stage, message, progress) {
  self.postMessage({ type: "status", stage, message, progress });
}

function executeLineInPython(line) {
  pyodide.globals.set("_cmd_line", String(line ?? ""));
  const rawJson = pyodide.runPython("_session.execute(_cmd_line)");
  return JSON.parse(rawJson);
}

async function initializeSimulator() {
  if (initialized) {
    const stateJson = pyodide.runPython("_initial_state");
    self.postMessage({
      type: "ready",
      banner:
        "Iniciando OS Simulator (Ubuntu Linux via WebAssembly)...\n" +
        "Kernel inicializado com sucesso. Digite 'help' para comandos.",
      state: JSON.parse(stateJson),
    });
    return;
  }

  postStatus("runtime", "Carregando runtime Python (WebAssembly)...", 20);
  pyodide = await loadPyodide({ indexURL: PYODIDE_BASE });

  postStatus("crypto", "Carregando biblioteca cryptography (AES-256-GCM)...", 50);
  await pyodide.loadPackage("cryptography");

  postStatus("bundle", "Desempacotando pacote os_simulator...", 75);
  const zipUrl = new URL("os_simulator.zip", self.location.href).href;
  const response = await fetch(zipUrl, { cache: "no-store" });
  if (!response.ok) {
    throw new Error(
      `Falha ao baixar os_simulator.zip (HTTP ${response.status} ${response.statusText}).`
    );
  }
  const archiveBytes = await response.arrayBuffer();
  pyodide.unpackArchive(archiveBytes, "zip");

  postStatus("kernel", "Inicializando SimulationKernel (Ubuntu Linux simulado)...", 90);
  await pyodide.runPythonAsync(BOOTSTRAP_PYTHON);

  const initialState = JSON.parse(pyodide.runPython("_initial_state"));
  initialized = true;

  self.postMessage({
    type: "ready",
    banner:
      `OS Simulator v${initialState.version} — Ubuntu Linux simulado no navegador (Pyodide/WebAssembly)\n` +
      "Kernel e subsistemas (VFS, E/S + RAID-5, Segurança AES-256-GCM, Memória Virtual, Escalonador) prontos.\n" +
      "Digite 'help' para listar todos os comandos ou clique nas demos das 5 etapas ao lado.",
    state: initialState,
  });
}

self.addEventListener("message", async (event) => {
  const msg = event.data || {};
  const { type, id } = msg;

  if (type === "init") {
    try {
      await initializeSimulator();
    } catch (err) {
      self.postMessage({
        type: "fatal_error",
        message: `Não foi possível iniciar o simulador no navegador: ${err?.message || String(err)}`,
      });
    }
    return;
  }

  if (!initialized || !pyodide) {
    self.postMessage({
      type: "fatal_error",
      message: "O runtime Python ainda não foi inicializado.",
    });
    return;
  }

  if (type === "exec") {
    try {
      const result = executeLineInPython(msg.line);
      self.postMessage({ type: "result", id, ...result });
    } catch (err) {
      self.postMessage({
        type: "result",
        id,
        success: false,
        output: "",
        error: `Falha na ponte Pyodide: ${err?.message || String(err)}`,
        cleared: false,
        exited: false,
      });
    }
    return;
  }

  if (type === "exec_batch") {
    const commands = Array.isArray(msg.commands) ? msg.commands : [];
    try {
      for (const cmd of commands) {
        const result = executeLineInPython(cmd);
        self.postMessage({
          type: "batch_step",
          id,
          command: cmd,
          ...result,
        });
      }
      self.postMessage({ type: "batch_done", id });
    } catch (err) {
      self.postMessage({
        type: "batch_done",
        id,
        error: `Falha ao executar roteiro em lote: ${err?.message || String(err)}`,
      });
    }
    return;
  }

  if (type === "reset") {
    try {
      const state = JSON.parse(pyodide.runPython("_session.reset()"));
      self.postMessage({ type: "reset_done", id, state });
    } catch (err) {
      self.postMessage({
        type: "fatal_error",
        message: `Erro ao reiniciar o SimulationKernel: ${err?.message || String(err)}`,
      });
    }
  }
});
