/* Controlador da interface web do OS Simulator (ponte com Web Worker Pyodide). */

const ALL_COMMANDS = [
  "mkdir", "create", "write_file", "read_file", "delete_file", "delete_directory",
  "rmdir", "rm", "fs_status", "ls", "cd", "pwd", "tree",
  "io_status", "io_scheduler", "io_benchmark", "ssd_status",
  "raid_status", "raid_fail", "raid_rebuild", "raid_init",
  "login", "logout", "whoami", "useradd", "userdel", "usermod",
  "groupadd", "groupdel", "groups", "chmod", "chown", "chgrp",
  "security_status", "encrypt_file", "decrypt_file",
  "antivirus_scan", "integrity_check", "audit_log",
  "create_process", "terminate_process", "memory_status", "memory_compact",
  "translate_address", "execute_step", "page_replacement", "page_table", "memory_map",
  "ps", "process_status", "process_admit", "thread_create", "thread_status",
  "sched_config", "sched_status", "sched_step", "sched_run", "process_syscall",
  "mutex_create", "mutex_lock", "mutex_unlock", "mutex_status", "mutex_demo",
  "deadlock_check", "memory_frames", "sim_metrics", "sim_timeline", "sim_reset",
  "help", "clear", "exit"
];

const STAGES = [
  {
    id: "etapa-1",
    title: "Etapa 1 — Sistema de Arquivos",
    description: "VFS, i-nodes, alocação de blocos, árvore e fragmentação.",
    commands: [
      "mkdir /demo",
      "create /demo/notas.txt --size 2KB",
      'write_file /demo/notas.txt "Simulador de SO no navegador"',
      "read_file /demo/notas.txt",
      "tree",
      "fs_status"
    ]
  },
  {
    id: "etapa-2",
    title: "Etapa 2 — E/S, SSD e RAID",
    description: "Escalonamento de braço (SSTF), SSD Wear Leveling e RAID-5.",
    commands: [
      "io_benchmark --algorithm sstf",
      "ssd_status",
      "raid_status",
      "raid_fail --disk 1",
      "raid_rebuild --disk 1"
    ]
  },
  {
    id: "etapa-3",
    title: "Etapa 3 — Segurança e Proteção",
    description: "Sessão POSIX, criptografia AES-256-GCM, antivírus e auditoria.",
    commands: [
      "whoami",
      "mkdir /seguro",
      "create /seguro/segredo.txt --size 1KB",
      'write_file /seguro/segredo.txt "Dados confidenciais AES-256-GCM"',
      "encrypt_file /seguro/segredo.txt --key chave123",
      "decrypt_file /seguro/segredo.txt --key chave123",
      "antivirus_scan /seguro/segredo.txt",
      "security_status"
    ]
  },
  {
    id: "etapa-4",
    title: "Etapa 4 — Memória Física e Virtual",
    description: "Alocação paginada, mapa de memória, MMU e Page Fault.",
    commands: [
      "create_process --name Editor --size 12KB --type normal",
      "memory_map",
      'execute_step --process Editor --instruction "LOAD 0"',
      "page_table --process Editor",
      "memory_status"
    ]
  },
  {
    id: "etapa-5",
    title: "Etapa 5 — Processos, Threads e Escalonamento",
    description: "Cenário Buffer_Video, mutex FIFO, métricas e diagrama de Gantt.",
    commands: [
      "mutex_demo --scenario buffer_video --quantum 4",
      "sim_metrics",
      "sim_timeline --gantt --limit 10",
      "deadlock_check"
    ]
  }
];

const terminalOutput = document.getElementById("terminal-output");
const terminalPane = document.getElementById("terminal-pane");
const promptForm = document.getElementById("prompt-form");
const promptLabel = document.getElementById("prompt-label");
const cmdInput = document.getElementById("cmd-input");
const busyIndicator = document.getElementById("busy-indicator");
const bootOverlay = document.getElementById("boot-overlay");
const bootMessage = document.getElementById("boot-message");
const bootProgress = document.getElementById("boot-progress");
const runtimeBadge = document.getElementById("runtime-badge");
const badgeUser = document.getElementById("badge-user");
const badgeCwd = document.getElementById("badge-cwd");
const badgeTick = document.getElementById("badge-tick");
const btnHelp = document.getElementById("btn-help");
const btnClear = document.getElementById("btn-clear");
const btnReset = document.getElementById("btn-reset");
const btnToggleSidebar = document.getElementById("btn-toggle-sidebar");
const btnCloseSidebar = document.getElementById("btn-close-sidebar");
const stagesPanel = document.getElementById("stages-panel");
const stagesList = document.getElementById("stages-list");

const commandHistory = [];
let historyIndex = -1;
let isReady = false;
let isBusy = false;
let currentPrompt = "[root@ubuntu-simulator:/]# ";
let nextRequestId = 1;
const pendingRequests = new Map();

function scrollTerminalToBottom() {
  terminalOutput.scrollTop = terminalOutput.scrollHeight;
}

function appendTextBlock(text, className = "") {
  if (!text) return;
  const wrapper = document.createElement("div");
  wrapper.className = "entry";
  const pre = document.createElement("pre");
  pre.className = className ? `entry-pre ${className}` : "entry-pre";
  pre.textContent = text;
  wrapper.appendChild(pre);
  terminalOutput.appendChild(wrapper);
  scrollTerminalToBottom();
}

function appendCommandEcho(promptText, commandText) {
  const wrapper = document.createElement("div");
  wrapper.className = "entry entry-command";

  const promptSpan = document.createElement("span");
  promptSpan.className = "entry-prompt";
  promptSpan.textContent = promptText;

  const cmdSpan = document.createElement("span");
  cmdSpan.className = "entry-cmd-text";
  cmdSpan.textContent = commandText;

  wrapper.appendChild(promptSpan);
  wrapper.appendChild(cmdSpan);
  terminalOutput.appendChild(wrapper);
  scrollTerminalToBottom();
}

function updateStateBadges(state) {
  if (!state) return;
  if (state.prompt) {
    currentPrompt = state.prompt;
    promptLabel.textContent = state.prompt;
  }
  if (state.user !== undefined) {
    badgeUser.textContent = state.user;
  }
  if (state.cwd !== undefined) {
    badgeCwd.textContent = state.cwd;
  }
  if (state.tick !== undefined) {
    badgeTick.textContent = `${state.tick} ms`;
  }
}

function setInteractiveControlsEnabled() {
  const canInteract = isReady && !isBusy;
  cmdInput.disabled = !canInteract;
  btnHelp.disabled = !canInteract;
  btnClear.disabled = !canInteract;
  btnReset.disabled = !canInteract;
  busyIndicator.hidden = !isBusy;

  const sidebarButtons = stagesList.querySelectorAll("button");
  sidebarButtons.forEach((button) => {
    button.disabled = !canInteract;
  });

  if (canInteract) {
    cmdInput.focus();
  }
}

function setBusy(busy) {
  isBusy = busy;
  setInteractiveControlsEnabled();
}

function renderResultPayload(payload) {
  if (payload.cleared) {
    terminalOutput.textContent = "";
  }
  if (payload.output) {
    appendTextBlock(payload.output);
  }
  if (!payload.success && payload.error) {
    appendTextBlock(`Erro: ${payload.error}`, "is-error");
  }
  updateStateBadges(payload);
}

function renderStagesSidebar() {
  stagesList.textContent = "";

  STAGES.forEach((stage) => {
    const card = document.createElement("section");
    card.className = "stage-card";

    const header = document.createElement("div");
    header.className = "stage-card-header";

    const titleWrap = document.createElement("div");
    const h3 = document.createElement("h3");
    h3.className = "stage-title";
    h3.textContent = stage.title;

    const desc = document.createElement("p");
    desc.className = "stage-desc";
    desc.textContent = stage.description;

    titleWrap.appendChild(h3);
    titleWrap.appendChild(desc);

    const demoBtn = document.createElement("button");
    demoBtn.type = "button";
    demoBtn.className = "btn btn-demo";
    demoBtn.textContent = "Executar Demo";
    demoBtn.dataset.stageId = stage.id;
    demoBtn.disabled = true;
    demoBtn.addEventListener("click", () => {
      runBatchCommands(stage.commands);
      closeMobileSidebar();
    });

    header.appendChild(titleWrap);
    header.appendChild(demoBtn);

    const chipList = document.createElement("div");
    chipList.className = "chip-list";

    stage.commands.forEach((command) => {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = "cmd-chip";
      chip.textContent = command;
      chip.disabled = true;
      chip.addEventListener("click", () => {
        runSingleCommand(command);
        closeMobileSidebar();
      });
      chipList.appendChild(chip);
    });

    card.appendChild(header);
    card.appendChild(chipList);
    stagesList.appendChild(card);
  });
}

function closeMobileSidebar() {
  stagesPanel.classList.remove("open");
  btnToggleSidebar.setAttribute("aria-expanded", "false");
}

function openMobileSidebar() {
  stagesPanel.classList.add("open");
  btnToggleSidebar.setAttribute("aria-expanded", "true");
}

const worker = new Worker("worker.js");

function runSingleCommand(line) {
  const trimmed = (line || "").trim();
  if (!trimmed || !isReady || isBusy) return;

  if (commandHistory[commandHistory.length - 1] !== trimmed) {
    commandHistory.push(trimmed);
  }
  historyIndex = commandHistory.length;

  appendCommandEcho(currentPrompt, trimmed);
  setBusy(true);

  const id = nextRequestId++;
  pendingRequests.set(id, { type: "exec" });
  worker.postMessage({ type: "exec", id, line: trimmed });
}

function runBatchCommands(commands) {
  if (!isReady || isBusy || !Array.isArray(commands) || commands.length === 0) return;
  setBusy(true);
  const id = nextRequestId++;
  pendingRequests.set(id, { type: "exec_batch" });
  worker.postMessage({ type: "exec_batch", id, commands });
}

function resetKernelSession() {
  if (!isReady || isBusy) return;
  setBusy(true);
  const id = nextRequestId++;
  pendingRequests.set(id, { type: "reset" });
  worker.postMessage({ type: "reset", id });
}

worker.addEventListener("message", (event) => {
  const msg = event.data || {};

  if (msg.type === "status") {
    bootMessage.textContent = msg.message || "Carregando...";
    if (typeof msg.progress === "number") {
      bootProgress.style.width = `${msg.progress}%`;
    }
    return;
  }

  if (msg.type === "ready") {
    isReady = true;
    bootProgress.style.width = "100%";
    bootOverlay.classList.add("hidden");
    runtimeBadge.textContent = "Kernel Ativo";
    runtimeBadge.className = "status-pill status-ready";
    updateStateBadges(msg.state);
    appendTextBlock(msg.banner, "is-banner");
    setInteractiveControlsEnabled();
    return;
  }

  if (msg.type === "fatal_error") {
    isReady = false;
    isBusy = false;
    bootOverlay.classList.add("hidden");
    runtimeBadge.textContent = "Falha ao Iniciar";
    runtimeBadge.className = "status-pill status-error";
    appendTextBlock(msg.message || "Erro fatal ao iniciar Pyodide.", "is-error");
    setInteractiveControlsEnabled();
    return;
  }

  if (msg.type === "result") {
    pendingRequests.delete(msg.id);
    renderResultPayload(msg);
    setBusy(false);
    return;
  }

  if (msg.type === "batch_step") {
    appendCommandEcho(currentPrompt, msg.command);
    renderResultPayload(msg);
    return;
  }

  if (msg.type === "batch_done") {
    pendingRequests.delete(msg.id);
    if (msg.error) {
      appendTextBlock(msg.error, "is-error");
    }
    setBusy(false);
    return;
  }

  if (msg.type === "reset_done") {
    pendingRequests.delete(msg.id);
    terminalOutput.textContent = "";
    updateStateBadges(msg.state);
    appendTextBlock(
      "SimulationKernel reiniciado com sucesso. Todos os subsistemas voltaram ao estado inicial.",
      "is-info"
    );
    setBusy(false);
  }
});

worker.addEventListener("error", (err) => {
  isReady = false;
  isBusy = false;
  bootOverlay.classList.add("hidden");
  runtimeBadge.textContent = "Erro no Worker";
  runtimeBadge.className = "status-pill status-error";
  appendTextBlock(`Erro no Web Worker: ${err.message || "falha desconhecida"}`, "is-error");
  setInteractiveControlsEnabled();
});

promptForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const value = cmdInput.value;
  if (!value.trim()) return;
  cmdInput.value = "";
  runSingleCommand(value);
});

cmdInput.addEventListener("keydown", (event) => {
  if (event.key === "ArrowUp") {
    if (commandHistory.length === 0) return;
    event.preventDefault();
    historyIndex = Math.max(0, historyIndex - 1);
    cmdInput.value = commandHistory[historyIndex] || "";
    return;
  }

  if (event.key === "ArrowDown") {
    if (commandHistory.length === 0) return;
    event.preventDefault();
    historyIndex = Math.min(commandHistory.length, historyIndex + 1);
    cmdInput.value = historyIndex < commandHistory.length ? commandHistory[historyIndex] : "";
    return;
  }

  if (event.key === "Tab") {
    const raw = cmdInput.value;
    if (!raw || raw.includes(" ")) return;
    const prefix = raw.toLowerCase();
    const matches = ALL_COMMANDS.filter((name) => name.startsWith(prefix));
    if (matches.length === 1) {
      event.preventDefault();
      cmdInput.value = `${matches[0]} `;
    } else if (matches.length > 1) {
      event.preventDefault();
      appendTextBlock(`Sugestões: ${matches.join("  ")}`, "is-info");
    }
    return;
  }

  if (event.ctrlKey && event.key.toLowerCase() === "l") {
    event.preventDefault();
    terminalOutput.textContent = "";
  }
});

terminalPane.addEventListener("click", () => {
  const selection = window.getSelection();
  if (selection && selection.toString().length > 0) {
    return;
  }
  if (isReady && !isBusy) {
    cmdInput.focus();
  }
});

btnHelp.addEventListener("click", () => runSingleCommand("help"));
btnClear.addEventListener("click", () => {
  terminalOutput.textContent = "";
  if (isReady && !isBusy) cmdInput.focus();
});
btnReset.addEventListener("click", resetKernelSession);
btnToggleSidebar.addEventListener("click", openMobileSidebar);
btnCloseSidebar.addEventListener("click", closeMobileSidebar);

renderStagesSidebar();
worker.postMessage({ type: "init" });
