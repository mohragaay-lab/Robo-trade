; Inno Setup script: turns the PyInstaller folder into "MoGreen-Setup.exe".
; Installs for the current user only (no administrator rights needed).
#define AppName "Mo Green"
#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif

[Setup]
AppId={{6C3E2A7B-5B9E-4C2A-9E61-7A1F0F2D8B11}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Mo Green
DefaultDirName={localappdata}\Programs\Mo Green
DefaultGroupName=Mo Green
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=MoGreen-Setup
SetupIconFile=mogreen.ico
UninstallDisplayIcon={app}\Mo Green.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=no

[Tasks]
Name: "startup"; Description: "Start Mo Green when I log in to Windows (recommended, so it never misses a trading day)"; Flags: checkedonce
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: checkedonce

[Files]
Source: "..\dist\Mo Green\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
Type: files; Name: "{userdesktop}\Robo Trader.lnk"
Type: files; Name: "{app}\Robo Trader.exe"

[Icons]
Name: "{group}\Mo Green"; Filename: "{app}\Mo Green.exe"
Name: "{userdesktop}\Mo Green"; Filename: "{app}\Mo Green.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Mo Green"; ValueData: """{app}\Mo Green.exe"" --no-browser"; Flags: uninsdeletevalue; Tasks: startup
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "Robo Trader"; Flags: deletevalue

[Run]
Filename: "{app}\Mo Green.exe"; Description: "Open Mo Green now"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "taskkill"; Parameters: "/IM ""Mo Green.exe"" /F"; Flags: runhidden; RunOnceId: "KillApp"

; Your settings, robo and history stay in %LOCALAPPDATA%\RoboTrader when you uninstall or update.

[Code]
// Close a running Mo Green (or the older Robo Trader) before copying files, so updates never stop at "unable to close applications".
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/IM "Mo Green.exe" /F', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/IM "Robo Trader.exe" /F', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Sleep(800);
  Result := '';
end;
