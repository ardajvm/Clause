$ErrorActionPreference = "Stop"

$Prefix = if ($env:CLAUSE_PREFIX) { $env:CLAUSE_PREFIX } else { Join-Path $env:LOCALAPPDATA "clause" }
$VenvDir = Join-Path $Prefix "venv"
$BinDir = Join-Path $Prefix "bin"
$Source = if ($env:CLAUSE_SOURCE) { $env:CLAUSE_SOURCE } else { "https://github.com/ardajvm/Clause/archive/refs/heads/main.zip" }

$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) {
    Write-Error "Python 3.11+ is required on PATH."
    exit 1
}

& python -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)"
if ($LASTEXITCODE -ne 0) {
    Write-Error "Python 3.11 or newer is required."
    exit 1
}

New-Item -ItemType Directory -Force -Path $BinDir | Out-Null
& python -m venv $VenvDir
$VenvPy = Join-Path $VenvDir "Scripts\python.exe"
$VenvClause = Join-Path $VenvDir "Scripts\clause.exe"

& $VenvPy -m pip install --quiet --upgrade $Source

$ShimPath = Join-Path $BinDir "clause.cmd"
Set-Content -Path $ShimPath -Value "@echo off`r`n`"$VenvClause`" %*`r`n" -Encoding ASCII

$UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
if ($UserPath -notlike "*$BinDir*") {
    [Environment]::SetEnvironmentVariable("Path", "$UserPath;$BinDir", "User")
    Write-Host "Added $BinDir to User PATH (restart your terminal to apply)."
}

& $VenvClause --version
Write-Host "Installed. Run 'clause doctor' to check compilers and 'clause config init' to configure."
