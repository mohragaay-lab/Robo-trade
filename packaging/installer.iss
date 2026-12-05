; Inno Setup script: turns the PyInstaller folder into "RoboTrader-Setup.exe".
; Installs for the current user only (no administrator rights needed).
#define AppName "Robo Trader"
#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif

[Setup]
AppId={{6C3E2A7B-5B9E-4C2A-9E61-7A1F0F2D8B11}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Trading Lab
DefaultDirName={localappdata}\Programs\Robo Trader
DefaultGroupName=Robo Trader
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=RoboTrader-Setup
SetupIconFile=robotrader.ico
UninstallDisplayIcon={app}\Robo Trader.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=no

[Tasks]
Name: "startup"; Description: "Start Robo Trader when I log in to Windows (recommended, so it never misses a trading day)"; Flags: checkedonce
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: checkedonce

[Files]
Source: "..\dist\Robo Trader\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Robo Trader"; Filename: "{app}\Robo Trader.exe"
Name: "{userdesktop}\Robo Trader"; Filename: "{app}\Robo Trader.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Robo Trader"; ValueData: """{app}\Robo Trader.exe"" --no-browser"; Flags: uninsdeletevalue; Tasks: startup

[Run]
Filename: "{app}\Robo Trader.exe"; Description: "Open Robo Trader now"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "taskkill"; Parameters: "/IM ""Robo Trader.exe"" /F"; Flags: runhidden; RunOnceId: "KillApp"

; Your settings, robo and history stay in %LOCALAPPDATA%\RoboTrader when you uninstall or update.

[Code]
// Close a running Robo Trader before copying files, so updates never stop at "unable to close applications".
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/IM "Robo Trader.exe" /F', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Sleep(800);
  Result := '';
end;
