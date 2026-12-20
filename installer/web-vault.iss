; Inno Setup 6 script for web-vault-mcp. Built by installer\build.ps1 (passes /DAppVersion).
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#define RepoUrl "https://github.com/WolfTasks/web-vault-mcp"

[Setup]
; Never change the AppId: it ties updates and the uninstaller together.
AppId={{90824A52-A7D8-4D54-93A3-4CB1E1F25230}
AppName=web-vault
AppVersion={#AppVersion}
AppPublisher=web-vault-mcp
AppPublisherURL={#RepoUrl}
AppSupportURL={#RepoUrl}/issues
DefaultDirName={localappdata}\Programs\web-vault-mcp
DefaultGroupName=web-vault
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
LicenseFile=..\LICENSE
OutputBaseFilename=web-vault-setup-{#AppVersion}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName=web-vault
UninstallDisplayIcon={app}\python\pythonw.exe
ShowLanguageDialog=no
LanguageDetectionMethod=uilanguage

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "german"; MessagesFile: "compiler:Languages\German.isl"

[Messages]
english.FinishedLabel=Setup has finished installing web-vault. Add sites in the web-vault window (Start menu).%n%nClaude Code permissions are yours to set: allow mcp__web-vault__list_sites and mcp__web-vault__web_read, see "Permissions" in the README:%n{#RepoUrl}#permissions
german.FinishedLabel=web-vault ist installiert. Seiten trägst du im web-vault-Fenster ein (Startmenü).%n%nDie Berechtigungen in Claude Code setzt du selbst: mcp__web-vault__list_sites und mcp__web-vault__web_read erlauben, siehe „Berechtigungen“ in der README:%n{#RepoUrl}/blob/main/README.de.md#berechtigungen

[CustomMessages]
english.RegisterClaude=Register with Claude Code (claude mcp add, user scope)
german.RegisterClaude=In Claude Code eintragen (claude mcp add, Benutzer-Ebene)
english.OpenManager=Open web-vault
german.OpenManager=web-vault öffnen
english.ManagerComment=Manage websites and tokens for web-vault
german.ManagerComment=Webseiten und Token für web-vault verwalten
english.ClaudeFailed=Registering with Claude Code failed (exit code %1). Run this command yourself:%n%n%2
german.ClaudeFailed=Das Eintragen in Claude Code ist fehlgeschlagen (Exit-Code %1). Bitte diesen Befehl selbst ausführen:%n%n%2
english.PurgeQuestion=Also delete all saved sites and their tokens from the Windows Credential Manager?%n%nChoose No to keep them for a later installation.
german.PurgeQuestion=Auch alle gespeicherten Seiten samt Token aus dem Windows-Anmeldeinformationsspeicher löschen?%n%nMit Nein bleiben sie für eine spätere Installation erhalten.
english.PurgeFailed=The saved sites could not be deleted (exit code %1). They remain in the Windows Credential Manager: open Credential Manager > Windows Credentials and remove the entries named web-vault-mcp by hand.
german.PurgeFailed=Die gespeicherten Seiten konnten nicht gelöscht werden (Exit-Code %1). Sie liegen weiter im Windows-Anmeldeinformationsspeicher: Anmeldeinformationsverwaltung > Windows-Anmeldeinformationen öffnen und die Einträge web-vault-mcp von Hand entfernen.
english.ContainerLeftover=Container mode was set up on this PC. The uninstaller stopped the service and removed its autostart entry, but WSL and the container were not cleaned up ("Remove container mode" in the web-vault window would have done that). Clean up by hand in WSL:%n%n1. incus config device remove <container> web-vault%n2. incus exec <container> -- su - <user> -c "claude mcp remove --scope user web-vault"%n3. Delete the line ending in "web-vault" from ~/.ssh/authorized_keys
german.ContainerLeftover=Auf diesem PC wurde der Container-Modus eingerichtet. Der Deinstaller hat den Dienst beendet und den Autostart-Eintrag entfernt, aber WSL und der Container wurden nicht aufgeräumt („Container-Modus entfernen“ im web-vault-Fenster hätte das vorher erledigt). Bitte von Hand in WSL aufräumen:%n%n1. incus config device remove <Container> web-vault%n2. incus exec <Container> -- su - <Benutzer> -c "claude mcp remove --scope user web-vault"%n3. Die Zeile, die auf „web-vault“ endet, aus ~/.ssh/authorized_keys löschen

[Tasks]
Name: "claudecode"; Description: "{cm:RegisterClaude}"; Check: ClaudeFound

[InstallDelete]
; Updates start from a clean Python tree so removed files do not linger.
Type: filesandordirs; Name: "{app}\python"

[UninstallDelete]
; Python writes __pycache__ at runtime; those files are not in the install log.
Type: filesandordirs; Name: "{app}\python"

[Files]
Source: "..\build\app\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
; Ends Claude Code's stdio servers (python.exe from {app}\python) before update/uninstall.
; Extracted to {tmp} for updates (the installed version may not have it), kept in {app} for the uninstaller.
Source: "stop_app_python.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "stop_app_python.py"; Flags: dontcopy

[Icons]
Name: "{group}\web-vault"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m web_vault gui"; WorkingDir: "{app}"; Comment: "{cm:ManagerComment}"
Name: "{group}\{cm:UninstallProgram,web-vault}"; Filename: "{uninstallexe}"

[Registry]
; Remembers that this installer registered web-vault in Claude Code, so only then the uninstaller removes it.
Root: HKCU; Subkey: "Software\web-vault-mcp"; ValueType: dword; ValueName: "RegisteredWithClaude"; ValueData: 1; Tasks: claudecode; Flags: uninsdeletekey

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: "-m web_vault gui"; WorkingDir: "{app}"; Description: "{cm:OpenManager}"; Flags: postinstall nowait skipifsilent

[Code]
var
  ClaudeChecked, ClaudeAvailable: Boolean;
  ServiceWasStopped, ServiceStarted: Boolean;

function RunCmd(const Command: String; var ResultCode: Integer): Boolean;
begin
  Result := Exec(ExpandConstant('{cmd}'), '/c ' + Command, '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;

function ClaudeFound(): Boolean;
var
  Code: Integer;
begin
  if not ClaudeChecked then
  begin
    ClaudeAvailable := RunCmd('where claude >nul 2>nul', Code) and (Code = 0);
    ClaudeChecked := True;
  end;
  Result := ClaudeAvailable;
end;

function McpAddCommand(): String;
begin
  Result := 'claude mcp add --scope user web-vault -- "' + ExpandConstant('{app}\python\python.exe') + '" -m web_vault serve';
end;

procedure RegisterWithClaude();
var
  Code: Integer;
begin
  { An existing entry (update, or an older path) is replaced so the path is current. }
  RunCmd('claude mcp remove --scope user web-vault >nul 2>nul', Code);
  if not RunCmd(McpAddCommand(), Code) or (Code <> 0) then
    SuppressibleMsgBox(FmtMessage(CustomMessage('ClaudeFailed'), [IntToStr(Code), McpAddCommand()]), mbError, MB_OK, IDOK);
end;

const
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';
  ContainerRunValue = 'web-vault-container';

procedure StopAppPython(const Script: String);
var
  Code: Integer;
begin
  { Claude Code's stdio servers (python.exe -m web_vault serve) have no window, so the Restart
    Manager cannot close them and the setup would abort. Claude Code reconnects via /mcp. }
  Exec(ExpandConstant('{app}\python\python.exe'), '-I "' + Script + '" "' + ExpandConstant('{app}\python') + '"',
    '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Result := '';
  { Update: a running container service and Claude Code's stdio servers hold files in python\
    (InstallDelete, file copy). Stop them first; errors are ignored (no service, older version). }
  if FileExists(ExpandConstant('{app}\python\python.exe')) then
  begin
    ServiceWasStopped := RegValueExists(HKCU, RunKey, ContainerRunValue);
    Exec(ExpandConstant('{app}\python\python.exe'), '-m web_vault container stop', '', SW_HIDE, ewWaitUntilTerminated, Code);
    ExtractTemporaryFile('stop_app_python.py');
    StopAppPython(ExpandConstant('{tmp}\stop_app_python.py'));
  end;
end;

procedure StartContainerService();
var
  Code: Integer;
begin
  { Container mode was set up (autostart value present): start the service again after the update. }
  if RegValueExists(HKCU, RunKey, ContainerRunValue) then
    if Exec(ExpandConstant('{app}\python\pythonw.exe'), '-m web_vault container run', '', SW_HIDE, ewNoWait, Code) then
      ServiceStarted := True;
end;

procedure DeinitializeSetup();
begin
  { Update cancelled or failed after the service was stopped: start the (old) service again. }
  if ServiceWasStopped and not ServiceStarted then
    StartContainerService();
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep <> ssPostInstall then
    Exit;
  if WizardIsTaskSelected('claudecode') then
    RegisterWithClaude();
  StartContainerService();
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Code: Integer;
begin
  if CurUninstallStep <> usUninstall then
    Exit;
  { Container mode: stop the service and its autostart; errors are ignored. WSL and the container are never touched here. }
  Exec(ExpandConstant('{app}\python\python.exe'), '-m web_vault container stop', '', SW_HIDE, ewWaitUntilTerminated, Code);
  RegDeleteValue(HKCU, RunKey, ContainerRunValue);
  if FileExists(ExpandConstant('{localappdata}\web-vault-mcp\container.json')) then
    SuppressibleMsgBox(CustomMessage('ContainerLeftover'), mbInformation, MB_OK, IDOK);
  if SuppressibleMsgBox(CustomMessage('PurgeQuestion'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
  begin
    if not Exec(ExpandConstant('{app}\python\python.exe'), '-m web_vault purge --yes', '', SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then
      SuppressibleMsgBox(FmtMessage(CustomMessage('PurgeFailed'), [IntToStr(Code)]), mbError, MB_OK, IDOK);
  end;
  if RegValueExists(HKCU, 'Software\web-vault-mcp', 'RegisteredWithClaude') then
    RunCmd('claude mcp remove --scope user web-vault >nul 2>nul', Code);
  { Last, so purge above could still run: end stdio servers that keep python\ files open. }
  if FileExists(ExpandConstant('{app}\stop_app_python.py')) then
    StopAppPython(ExpandConstant('{app}\stop_app_python.py'));
end;
