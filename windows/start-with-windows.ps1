# Makes Robo Trader open by itself every time you log in to Windows.
# Run once from the robo-trader folder:   powershell -ExecutionPolicy Bypass -File windows\start-with-windows.ps1
$folder = Split-Path -Parent $PSScriptRoot
$startup = [Environment]::GetFolderPath("Startup")
$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut("$startup\Robo Trader.lnk")
$link.TargetPath = "$folder\Robo Trader.bat"
$link.WorkingDirectory = $folder
$link.WindowStyle = 7
$link.Save()
Write-Host "Done. Robo Trader will open each time you log in. To undo, delete 'Robo Trader' from: $startup"
