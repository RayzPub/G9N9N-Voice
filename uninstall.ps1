$ErrorActionPreference = 'SilentlyContinue'

Get-Process -Name 'G9N9N-Voice' | Stop-Process -Force
Start-Sleep -Milliseconds 400

$shortcutPath = Join-Path ([Environment]::GetFolderPath('Programs')) 'G9N9N-Voice.lnk'
Remove-Item -LiteralPath $shortcutPath -Force
Remove-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name 'G9N9N-Voice'
Remove-Item -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\G9N9N-Voice' -Recurse -Force

$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not (Test-Path -LiteralPath (Join-Path $dir '.git'))) {
    Start-Process -FilePath 'cmd.exe' -ArgumentList "/c ping 127.0.0.1 -n 2 >nul & rmdir /s /q `"$dir`"" -WindowStyle Hidden
}
