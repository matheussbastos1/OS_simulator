# Guia de Execução e Build no Windows — OS Simulator

Este guia apresenta instruções objetivas para **executar o executável standalone (`os_simulator.exe`)** em qualquer computador com Windows 11 sem necessidade de Python instalado, bem como para **compilar um novo binário** a partir do código-fonte.

---

## 1. Para Professores e Avaliadores (Execução Direta Sem Python)

O arquivo `os_simulator.exe` empacota o interpretador Python, todos os módulos do **OS Simulator** (Etapas 1 a 5) e a biblioteca criptográfica nativa `cryptography` (AES-256-GCM) em um único binário de console (`--onefile --console`).

### 1.1. Como executar

1. Copie ou mantenha o arquivo `os_simulator.exe` em qualquer pasta de sua preferência (por exemplo, `dist\os_simulator.exe` ou Área de Trabalho).
2. Abra o **PowerShell** ou **Prompt de Comando (`cmd.exe`)** na pasta onde está o executável (ou clique duas vezes no `.exe`).
3. Execute:

```powershell
.\os_simulator.exe
```

Opções auxiliares disponíveis na linha de comando:

```powershell
.\os_simulator.exe --help
.\os_simulator.exe --version
```

> **Isolamento garantido:** Todos os diretórios, arquivos, blocos de disco, arranjos RAID, usuários, ACLs, molduras de RAM e filas de escalonamento simulados existem **exclusivamente na memória do processo**, sem criar pastas, arquivos ou alterações reais no sistema de arquivos do Windows.

### 1.2. Roteiro Rápido de Validação dos 5 Subsistemas

Após iniciar `.\os_simulator.exe`, você pode validar os cinco subsistemas diretamente no shell interativo `[root@ubuntu-simulator:/]#`:

1. **Sistema de Arquivos (Etapa 1):**
   ```text
   mkdir /demo
   create /demo/nota.txt --size 1KB
   write_file /demo/nota.txt "Teste de armazenamento em memória"
   read_file /demo/nota.txt
   tree
   fs_status
   ```
2. **Entrada/Saída, SSD e RAID 5 (Etapa 2):**
   ```text
   io_status
   io_scheduler --set sstf
   io_benchmark --queue 98,183,37,122,14 --head 53
   ssd_status
   raid_status
   raid_fail --disk 1
   raid_rebuild --disk 1
   ```
3. **Segurança, ACLs e Criptografia AES-256-GCM (Etapa 3):**
   ```text
   useradd aluno --group users --password 123
   chmod 750 /demo/nota.txt
   encrypt_file /demo/nota.txt --key ChaveDemo123
   decrypt_file /demo/nota.txt --key ChaveDemo123
   integrity_check --register /demo/nota.txt
   antivirus_scan /demo
   login --user aluno --password 123
   read_file /demo/nota.txt
   logout
   audit_log --limit 10
   ```
4. **Gerenciamento de Memória Real e Virtual (Etapa 4):**
   ```text
   create_process --name DriverA --size 512KB --type critical
   create_process --name DriverB --size 256KB --type critical
   terminate_process --name DriverA
   memory_compact --reserved
   create_process --name AppTeste --size 8KB --type normal
   execute_step --process AppTeste --instruction "LOAD Página 0"
   page_table --process AppTeste
   memory_map
   memory_status
   ```
5. **Processos, Escalonamento e Concorrência (Etapa 5):**
   ```text
   sched_config --quantum 2
   create_process --name Tarefa1 --size 4KB --type normal --priority 1 --burst 4
   sched_run --max-ms 20
   mutex_demo --scenario buffer_video --quantum 2
   deadlock_check
   sim_metrics
   sim_timeline --gantt
   exit
   ```

---

## 2. Para Desenvolvedores (Geração do Executável com `build.ps1`)

### 2.1. Pré-requisitos

- **Sistema Operacional:** Windows 11 (64-bit)
- **Interpretador:** Python 3.11+ (recomendado Python 3.13) acessível no `PATH` via comando `python`
- **Shell:** Windows PowerShell 5.1 ou PowerShell 7 (`pwsh`)
- **Dependências:** `requirements.txt` (`cryptography>=42.0.0`) e `pyinstaller`

### 2.2. Gerando o binário

Na raiz do repositório, execute:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

O script `build.ps1` executa automaticamente:
1. Validação de parâmetros (`-OutputDir` e `-SkipDependencyInstall`) e presença de `requirements.txt` e `launcher.py`;
2. Instalação/verificação de `cryptography` e `pyinstaller` via `pip` (ou validação rápida quando `-SkipDependencyInstall` é informado);
3. Limpeza prévia de `build/` e do diretório de saída (`dist/` por padrão);
4. Compilação PyInstaller sobre `launcher.py` (`--onefile --console --name os_simulator --specpath build --paths . --collect-all cryptography --hidden-import _cffi_backend`);
5. Validação do arquivo gerado (`dist\os_simulator.exe` > 0 bytes) e exibição do tamanho final em MB.

### 2.3. Parâmetros do `build.ps1`

| Parâmetro | Tipo | Padrão | Descrição |
|---|---|---|---|
| `-SkipDependencyInstall` | `[switch]` | `$false` | Pula o `pip install` e apenas verifica se `PyInstaller` e `cryptography` já estão importáveis no Python ativo. |
| `-OutputDir` | `[string]` | `"dist"` | Define o diretório de destino para o `os_simulator.exe` gerado (não aceita vazio ou apenas espaços). |

Exemplos:

```powershell
# Build usando dependências já instaladas no ambiente atual
.\build.ps1 -SkipDependencyInstall

# Build direcionado a outra pasta de saída
.\build.ps1 -OutputDir "release_win"
```

### 2.4. Política de Não Versionamento

Os diretórios `dist/` e `build/`, assim como arquivos `*.spec` e `*.manifest`, estão listados no `.gitignore` e **não devem ser commitados no Git**. O arquivo `.spec` temporário é direcionado para `build\os_simulator.spec`, mantendo a raiz do projeto limpa.

### 2.5. Limitações Conhecidas

- **Tempo de inicialização (`--onefile`):** Na primeira execução ou a cada abertura do `os_simulator.exe`, o bootloader do PyInstaller extrai o runtime empacotado para um diretório temporário em `%TEMP%`, o que pode causar um pequeno atraso inicial de 1 a 2 segundos.
- **Avisos de SmartScreen / Antivírus:** Por se tratar de um binário acadêmico gerado localmente sem assinatura digital (Authenticode), o Windows Defender SmartScreen ou soluções antivírus podem exibir um aviso preventivo na primeira execução.
- **Arquitetura alvo:** O executável gerado destina-se exclusivamente ao **Windows 11 / Windows 64-bit (`win_amd64`)**; para outros sistemas operacionais, execute diretamente via Python (`python -m os_simulator.cli`).
- **Estado 100% efêmero em memória:** Conforme a regra de isolamento total da simulação, arquivos, diretórios, discos RAID, usuários, processos e páginas de memória existem apenas na RAM da sessão atual e não persistem após encerrar o executável.
