# Chamado pelo instalador da mesa depois de copiar os arquivos.
# Garante o Python 3.12 (com o lançador "py") e roda ferramentas\configurar.py.
param([string]$Modelos = "")

$ErrorActionPreference = "Continue"
$raiz = Split-Path -Parent $PSScriptRoot
$nome = "Mesa de RPG"
try { $nome = (Get-Content (Join-Path $raiz "ferramentas\atualizacao.json") -Raw | ConvertFrom-Json).nome } catch {}
$Host.UI.RawUI.WindowTitle = "$nome - configurando a mesa"
Set-Location $raiz
$log = Join-Path $raiz "instalacao.log"
Start-Transcript -Path $log -Append | Out-Null

function Achar-Python {
    $cands = @(
        (Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"),
        (Join-Path $env:ProgramFiles "Python312\python.exe")
    )
    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py) {
        $exe = & $py.Source -3.12 -c "import sys; print(sys.executable)" 2>$null
        if ($LASTEXITCODE -eq 0 -and $exe) { return $exe.Trim() }
    }
    foreach ($c in $cands) { if (Test-Path $c) { return $c } }
    return $null
}

Write-Host ""
Write-Host ("  " + $nome.ToUpper() + " - configurando a mesa") -ForegroundColor Red
Write-Host "  (esta janela fecha sozinha no fim; pode demorar alguns minutos)"
Write-Host ""

$python = Achar-Python
if (-not $python) {
    Write-Host "  Baixando o Python 3.12..."
    $inst = Join-Path $env:TEMP "python-3.12-instalador.exe"
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest "https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe" -OutFile $inst -UseBasicParsing
    Write-Host "  Instalando o Python 3.12..."
    Start-Process $inst -Wait -ArgumentList "/quiet", "InstallAllUsers=0", "PrependPath=1", "Include_launcher=1", "InstallLauncherAllUsers=0", "Include_test=0", "Include_tcltk=1"
    Remove-Item $inst -ErrorAction SilentlyContinue
    $python = Achar-Python
}
if (-not $python) {
    Write-Host ""
    Write-Host "  Nao consegui instalar o Python 3.12. Instale pelo site python.org (versao 3.12," -ForegroundColor Yellow
    Write-Host "  marque 'Add python.exe to PATH') e rode o instalador da mesa de novo." -ForegroundColor Yellow
    Read-Host "  Enter para fechar"
    exit 1
}
Write-Host "  Python: $python"

$argsCfg = @("ferramentas\configurar.py")
if ($Modelos) { $argsCfg += @("--modelos", $Modelos) }
& $python @argsCfg

Stop-Transcript | Out-Null
Write-Host ""
Write-Host "  Tudo pronto. Esta janela fecha em 10 segundos." -ForegroundColor Green
Start-Sleep -Seconds 10
