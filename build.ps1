$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    $python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    & $python -m unittest discover -v
    if ($LASTEXITCODE) { throw 'Tests failed' }
    & $python -m PyInstaller --noconfirm G9N9N-Mic.spec
    if ($LASTEXITCODE) { throw 'Packaging failed' }
    Copy-Item -LiteralPath '使用说明.txt' -Destination 'dist\G9N9N-Mic\' -Force
    if (Test-Path -LiteralPath 'remote.local') {
        Copy-Item -LiteralPath 'remote.local' -Destination 'dist\G9N9N-Mic\' -Force
    }
} finally {
    Pop-Location
}
