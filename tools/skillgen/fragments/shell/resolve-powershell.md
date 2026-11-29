# Select an installed graphify fork. Never installs, upgrades or fetches anything.
# Accepted: a graphifyy version X.Y.Z+ext.N of at least 0.9.120+ext.2, the first
# build that calls no model unless asked.
New-Item -ItemType Directory -Force -Path graphify-out | Out-Null
Remove-Item -Force -ErrorAction SilentlyContinue graphify-out\.graphify_python
# Single quotes only: Windows PowerShell 5.1 mangles double quotes in native arguments.
$GfProbe = @'
import sys
sys.path[:] = [p for p in sys.path if p]
import re
from importlib import metadata
try:
    version = metadata.version('graphifyy')
except metadata.PackageNotFoundError:
    sys.exit(3)
found = re.fullmatch(r'([0-9]+)[.]([0-9]+)[.]([0-9]+)[+]ext[.]([0-9]+)', version)
if not found or tuple(map(int, found.groups())) < (0, 9, 120, 2):
    sys.exit(1)
sys.stdout.write('graphify-fork-ok')
'@
# 0 accepted, 3 no graphifyy there, anything else rejected
function Test-GraphifyPython($Python) {
    try {
        $Out = & $Python -c $GfProbe 2>$null
        if ($LASTEXITCODE -eq 0 -and "$Out" -ne 'graphify-fork-ok') { return 1 }
        return $LASTEXITCODE
    } catch { return 1 }
}
function Stop-Graphify($Reason) {
    throw "graphify: $Reason Nothing was installed. Stop and ask the user to provide the fork build; never install graphify from a package index."
}
$GRAPHIFY_PYTHON = $null
$UvToolDir = $null
if (Get-Command uv -ErrorAction SilentlyContinue) { $UvToolDir = "$(uv tool dir 2>$null)".Trim() }
# A graphify on PATH is what a bare command would run, so it must pass too.
$PathPython = $null
$GraphifyCmd = Get-Command graphify -ErrorAction SilentlyContinue
if ($GraphifyCmd) {
    $BinDir = Split-Path $GraphifyCmd.Source
    $PathPython = Join-Path $BinDir 'python.exe'
    # pip into a system or conda Python puts python.exe one level above Scripts.
    if (-not (Test-Path $PathPython) -and (Split-Path $BinDir -Leaf) -eq 'Scripts') {
        $PathPython = Join-Path (Split-Path $BinDir) 'python.exe'
    }
    # A uv tool shim has no python.exe beside it; its interpreter is in the tool folder.
    if (-not (Test-Path $PathPython) -and $UvToolDir -and ($BinDir -eq "$(uv tool dir --bin 2>$null)".Trim())) {
        $PathPython = Join-Path $UvToolDir 'graphifyy\Scripts\python.exe'
    }
    if (-not (Test-Path $PathPython)) {
        Stop-Graphify "cannot tell which Python runs the graphify on PATH ($($GraphifyCmd.Source)): it is not from a venv, system pip, conda or uv-managed tool environment (pipx shims are not supported)."
    }
    if ((Test-GraphifyPython $PathPython) -ne 0) {
        Stop-Graphify 'the graphify on PATH is not an accepted fork build.'
    }
}
# The project environment, then the active one: their version is the pin.
foreach ($EnvDir in @('.venv', $env:VIRTUAL_ENV)) {
    if ($GRAPHIFY_PYTHON -or -not $EnvDir) { continue }
    $Candidate = Join-Path $EnvDir 'Scripts\python.exe'
    if (-not (Test-Path $Candidate)) { continue }
    $Status = Test-GraphifyPython $Candidate
    if ($Status -eq 0) { $GRAPHIFY_PYTHON = $Candidate }
    elseif ($Status -ne 3) { Stop-Graphify "$EnvDir holds a graphify that is not an accepted fork build." }
}
if (-not $GRAPHIFY_PYTHON) {
    $Candidates = @($PathPython)
    if ($UvToolDir) { $Candidates += Join-Path $UvToolDir 'graphifyy\Scripts\python.exe' }
    $Candidates += 'python'
    foreach ($Candidate in $Candidates) {
        if ($Candidate -and (Test-GraphifyPython $Candidate) -eq 0) { $GRAPHIFY_PYTHON = $Candidate; break }
    }
}
if (-not $GRAPHIFY_PYTHON) { Stop-Graphify 'no accepted fork build is installed.' }
$GRAPHIFY_PYTHON = "$(& $GRAPHIFY_PYTHON -c 'import sys; print(sys.executable)')".Trim()
# `Out-File -Encoding utf8` always writes a BOM on Windows PowerShell 5.1 (utf8NoBOM
# only exists from PowerShell 6), and that BOM rides into the saved path, so the hook
# rebuild fails with WinError 123 (#3028). WriteAllText with an explicit BOM-less
# encoding writes the bytes POSIX writes, and adds no trailing newline.
$Utf8NoBom = New-Object System.Text.UTF8Encoding $false
[System.IO.File]::WriteAllText((Join-Path $PWD 'graphify-out\.graphify_python'), [string]$GRAPHIFY_PYTHON, $Utf8NoBom)
