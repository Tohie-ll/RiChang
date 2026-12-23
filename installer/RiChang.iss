; RiChang Windows 安装包（Inno Setup 6）
; 构建：先 python installer/build_exe.py，再 python installer/build_setup_exe.py
; 输出：dist/RiChang-Setup.exe（单文件，按用户安装，无需管理员权限、无需预装 Python）

#ifndef MyAppVersion
  #define MyAppVersion "1.1.0"
#endif

#define MyAppName "RiChang"
#define MyAppDisplayName "RiChang 今日用量控制器"
#define MyAppPublisher "Tohie-ll"
#define MyAppURL "https://github.com/Tohie-ll/RiChang"
#define MyAppExeName "RiChang.exe"

[Setup]
AppId={{B7E3B6F1-6D0E-4E6A-9E0A-2F5B0C4D8A11}
AppName={#MyAppDisplayName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppDisplayName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}/releases
VersionInfoVersion={#MyAppVersion}
DefaultDirName={localappdata}\RiChang
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=RiChang-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayName={#MyAppDisplayName}
CloseApplications=no

[Files]
Source: "..\build\exe-dist\RiChang.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\config.example.json"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion

[InstallDelete]
Type: files; Name: "{app}\*.py"
Type: files; Name: "{app}\*.pyc"
Type: files; Name: "{app}\install.bat"
Type: files; Name: "{app}\uninstall.bat"
Type: files; Name: "{app}\启动悬浮挂件.bat"
Type: files; Name: "{app}\README.md"
Type: files; Name: "{app}\LICENSE"
Type: files; Name: "{app}\config.example.json"
Type: filesandordirs; Name: "{app}\static"
Type: filesandordirs; Name: "{app}\__pycache__"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式（打开主界面）"; Flags: unchecked

[Icons]
Name: "{group}\打开主界面"; Filename: "{app}\{#MyAppExeName}"; Parameters: "--server"; WorkingDir: "{app}"
Name: "{group}\卸载 {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\RiChang 主界面"; Filename: "{app}\{#MyAppExeName}"; Parameters: "--server"; WorkingDir: "{app}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "RichangTokenWidget"; ValueData: """{app}\{#MyAppExeName}"" --watchdog"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\{#MyAppExeName}"; Parameters: "--watchdog"; Description: "启动守护进程（Claude 打开时自动显示挂件）"; Flags: nowait runhidden postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM {#MyAppExeName}"; Flags: runhidden; RunOnceId: "StopRiChang"

[UninstallDelete]
Type: files; Name: "{app}\config.json"
Type: files; Name: "{app}\config.json.lock"
Type: files; Name: "{app}\watchdog.log"
Type: files; Name: "{app}\crash.log"
Type: files; Name: "{app}\crash.log.1"
Type: files; Name: "{app}\*.py"
Type: files; Name: "{app}\*.pyc"
Type: files; Name: "{app}\*.bat"
Type: files; Name: "{app}\config.example.json"
Type: filesandordirs; Name: "{app}\static"
Type: filesandordirs; Name: "{app}\__pycache__"
Type: dirifempty; Name: "{app}"

[Code]
procedure StopLegacyPython();
var
  ResultCode: Integer;
  PS: String;
begin
  { 结束旧版（源码 / zip 安装）由 pythonw.exe 运行的 guardian 与挂件，避免它继续占用互斥体、界面停留在旧版 }
  PS := '1..2 | ForEach-Object { Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and ($_.CommandLine -match ''watchdog\.py|widget\.py|richang\.py'') -and ($_.Name -eq ''pythonw.exe'' -or $_.Name -eq ''python.exe'') } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }; Start-Sleep -Milliseconds 400 }';
  Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'), '-NoProfile -ExecutionPolicy Bypass -Command "' + PS + '"', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM {#MyAppExeName}', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  StopLegacyPython();
  Result := '';
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    StopLegacyPython();
end;
