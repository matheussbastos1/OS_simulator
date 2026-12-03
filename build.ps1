<#
.SYNOPSIS
    Empacota o OS Simulator como executável standalone Windows (.exe) via PyInstaller.

.PARAMETER SkipDependencyInstall
    Quando informado, não executa pip install; apenas valida que PyInstaller e cryptography
    já estão disponíveis no ambiente Python ativo.

.PARAMETER OutputDir
    Diretório de saída onde os_simulator.exe será gerado (padrão: "dist").
#>
[CmdletBinding()]
param(
    [switch]$SkipDependencyInstall,
    [string]$OutputDir = "dist"
)

$ErrorActionPreference = 'Stop'

if ([string]::IsNullOrWhiteSpace($OutputDir)) {
    [Console]::Error.WriteLine("[build.ps1] Erro: parâmetro -OutputDir não pode ser vazio.")
    exit 1
}

$repoRoot = if ($PSScriptRoot) { $PSScriptRoot } else { (Get-Location).Path }
Push-Location $repoRoot
try {
    $requirementsPath = Join-Path $repoRoot "requirements.txt"
    if (-not (Test-Path -LiteralPath $requirementsPath -PathType Leaf)) {
        [Console]::Error.WriteLine("[build.ps1] Erro: arquivo requirements.txt não encontrado na raiz.")
        exit 1
    }

    $launcherPath = Join-Path $repoRoot "launcher.py"
    if (-not (Test-Path -LiteralPath $launcherPath -PathType Leaf)) {
        [Console]::Error.WriteLine("[build.ps1] Erro: arquivo launcher.py não encontrado na raiz.")
        exit 1
    }

    if (-not $SkipDependencyInstall) {
        Write-Output "[build.ps1] Verificando/instalando dependências (requirements.txt e pyinstaller)..."
        & python -m pip install -r requirements.txt pyinstaller
        if ($LASTEXITCODE -ne 0) {
            [Console]::Error.WriteLine("[build.ps1] Erro: falha ao instalar dependências via pip (código $LASTEXITCODE).")
            exit $LASTEXITCODE
        }
    }
    else {
        Write-Output "[build.ps1] Validando dependências pré-instaladas (PyInstaller e cryptography)..."
        $prevEap = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        & python -c "import PyInstaller, cryptography"
        $depExit = $LASTEXITCODE
        $ErrorActionPreference = $prevEap
        if ($depExit -ne 0) {
            [Console]::Error.WriteLine("[build.ps1] Erro: PyInstaller e/ou cryptography não estão disponíveis no ambiente Python ativo.")
            exit 1
        }
    }

    if (Test-Path -LiteralPath "build") {
        Remove-Item -LiteralPath "build" -Recurse -Force
    }
    if (Test-Path -LiteralPath $OutputDir) {
        Remove-Item -LiteralPath $OutputDir -Recurse -Force
    }

    $workPath = Join-Path "build" "work"
    Write-Output "[build.ps1] Executando PyInstaller (--onefile --console)..."
    & python -m PyInstaller `
        --noconfirm `
        --clean `
        --onefile `
        --console `
        --name os_simulator `
        --specpath build `
        --distpath $OutputDir `
        --workpath $workPath `
        --paths . `
        --collect-all cryptography `
        --hidden-import _cffi_backend `
        launcher.py
    if ($LASTEXITCODE -ne 0) {
        [Console]::Error.WriteLine("[build.ps1] Erro: PyInstaller falhou com código de saída $LASTEXITCODE.")
        exit $LASTEXITCODE
    }

    $exePath = Join-Path $OutputDir "os_simulator.exe"
    if (-not (Test-Path -LiteralPath $exePath -PathType Leaf)) {
        [Console]::Error.WriteLine("[build.ps1] Erro: executável esperado não foi encontrado em '$exePath'.")
        exit 1
    }

    $exeInfo = Get-Item -LiteralPath $exePath
    if ($exeInfo.Length -le 0) {
        [Console]::Error.WriteLine("[build.ps1] Erro: executável gerado em '$exePath' está vazio (0 bytes).")
        exit 1
    }

    $sizeMb = [Math]::Round($exeInfo.Length / 1MB, 2).ToString("0.00", [System.Globalization.CultureInfo]::InvariantCulture)
    Write-Output ("[build.ps1] Executável gerado com sucesso: {0} ({1} MB)" -f $exePath, $sizeMb)
    exit 0
}
finally {
    Pop-Location
}
