param([string]$Python = '')
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$taskPython = if ($Python) { $Python } else { Join-Path $PSScriptRoot '.venv\Scripts\python.exe' }
if (-not (Test-Path -LiteralPath $taskPython)) {
    throw 'Create a Python virtual environment and install requirements-build.txt first. See README.md.'
}
if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'tools\ffmpeg.exe'))) {
    throw 'FFmpeg tools are missing. See README.md.'
}
# PowerShell 5.1 turns any native stderr output into a terminating error while
# $ErrorActionPreference is 'Stop'; PyInstaller writes routine warnings there.
# Run external tools with Continue, then fail only on a non-zero exit code.
function Invoke-Native {
    param([string]$FilePath, [string[]]$Arguments, [string]$Failure)
    $taskPreviousErrorAction = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        & $FilePath @Arguments 2>&1 | ForEach-Object {
            if ($_ -is [System.Management.Automation.ErrorRecord]) { Write-Host $_.Exception.Message }
            else { Write-Host $_ }
        }
        $taskExitCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $taskPreviousErrorAction
    }
    if ($taskExitCode -ne 0) { throw $Failure }
}
$env:PYTHONPATH = $PSScriptRoot
$taskOriginalPath = $env:PATH
$taskPreviousErrorAction = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
$taskBasePrefix = & $taskPython -c "import sys; print(sys.base_prefix)" 2>$null
$ErrorActionPreference = $taskPreviousErrorAction
# Keep unrelated developer tools' ICU/OpenSSL DLLs out of the frozen application.
# Conda-based venvs keep Qt/OpenSSL DLLs under Library\bin, so add it only when
# present; a plain venv keeps the stricter whitelist.
$taskDllDirs = @((Split-Path -Parent $taskPython), $taskBasePrefix)
$taskCondaBin = Join-Path $taskBasePrefix 'Library\bin'
if (Test-Path -LiteralPath $taskCondaBin) { $taskDllDirs += $taskCondaBin }
$env:PATH = (($taskDllDirs + @("$env:SystemRoot\System32", $env:SystemRoot)) -join ';')
try {
Invoke-Native -FilePath $taskPython -Arguments @('scripts/make_icon.py') -Failure 'Icon generation failed.'
Invoke-Native -FilePath $taskPython -Arguments @('scripts/collect_licenses.py') -Failure 'License collection failed.'
Invoke-Native -FilePath $taskPython -Arguments @('-m', 'PyInstaller', '--clean', '--noconfirm', 'Shiying.spec') -Failure 'PyInstaller build failed.'
foreach ($taskDocument in @('README.md', 'LICENSE', 'THIRD_PARTY_NOTICES.md', 'docs\INSTALL.md')) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $taskDocument) -Destination (Join-Path $PSScriptRoot 'dist\Shiying') -Force
}
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'third_party') -Destination (Join-Path $PSScriptRoot 'dist\Shiying') -Recurse -Force
Write-Output 'Built: dist\Shiying\Shiying.exe'
} finally {
    $env:PATH = $taskOriginalPath
}
