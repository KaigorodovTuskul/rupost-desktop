; RuPost Desktop — per-user installer for Windows 10/11.
; No administrator rights: everything goes into %LOCALAPPDATA%.
;
; Build with build-installer.bat, which passes /DAppVersion from pyproject.toml.
; Requires Inno Setup 6: winget install JRSoftware.InnoSetup

#ifndef AppVersion
  #define AppVersion "0.2.0"
#endif

#define AppName "RuPost"
#define AppExe "rupost-desktop.exe"
#define AppId "{{6F1B2C64-3E1D-4C79-9F52-6C8E5C1A7B30}"

[Setup]
AppId={#AppId}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=KaigorodovTuskul
AppPublisherURL=https://github.com/KaigorodovTuskul/rupost-desktop
DefaultDirName={localappdata}\RuPost
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=rupost-desktop-{#AppVersion}-setup
SetupIconFile=src\rupost_desktop\assets\rupost.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
MinVersion=10.0
AllowUNCPath=no

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "autostart"; Description: "Запускать при входе в систему"; GroupDescription: "Дополнительно:"; Flags: unchecked

[Files]
Source: "dist\rupost-desktop\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\Удалить {#AppName}"; Filename: "{uninstallexe}"
Name: "{userstartup}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: autostart

[Run]
; Clickable toasts need the AUMID and its activator in HKCU.
Filename: "{app}\{#AppExe}"; Parameters: "--register"; Flags: runhidden waituntilterminated
Filename: "{app}\{#AppExe}"; Description: "Запустить {#AppName}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\{#AppExe}"; Parameters: "--unregister"; Flags: runhidden waituntilterminated; RunOnceId: "unregister-toast"

[UninstallDelete]
Type: filesandordirs; Name: "{app}"
; Settings, the letter feed and the stored password are deliberately kept.
; Remove them by hand if the mailbox is no longer used:
;   %LOCALAPPDATA%\RuPostNotifier and the "RuPostNotifier" Credential Manager entry.
