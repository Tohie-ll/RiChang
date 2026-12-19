; RiChang Windows 安装包（Inno Setup 6）
; 构建：先 python installer/build_exe.py，再 python installer/build_setup_exe.py
; 输出：dist/RiChang-Setup.exe（单文件，按用户安装，无需管理员权限、无需预装 Python）

#ifndef MyAppVersion
  #define MyAppVersion "1.0.0"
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
Type: dirifempty; Name: "{app}"

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM {#MyAppExeName}', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Result := '';
end;
