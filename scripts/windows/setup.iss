; package.ps1 gives Name, Slug, Window, Guid, Publisher, PublisherUrl, Repository, RegistryKey, AppRoot and the four below,
; and sometimes AfterInstall, Commands and ShortcutId.
; An app can add sections in its own packaging/windows/setup.iss, which is read at the end. Its code can use the same
; events as the code here with an attribute: <event('CurStepChanged')>.
#ifndef Version
  #error Version is required
#endif
#ifndef Architecture
  #error Architecture is required
#endif
#ifndef PackageDir
  #error PackageDir is required
#endif
#ifndef OutputDir
  #error OutputDir is required
#endif
#if Architecture == "arm64"
  #define Allowed "arm64"
#else
  #define Allowed "x64os"
#endif

[Setup]
AppId={{{#Guid}}
AppName={#Name}
AppVersion={#Version}
AppPublisher={#Publisher}
AppPublisherURL={#PublisherUrl}
AppSupportURL={#Repository}/issues
AppUpdatesURL={#Repository}/releases
DefaultDirName={localappdata}\Programs\{#Name}
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableWelcomePage=no
UninstallDisplayIcon={app}\{#Window}.exe
PrivilegesRequired=lowest
ArchitecturesAllowed={#Allowed}
ArchitecturesInstallIn64BitMode={#Allowed}
CloseApplications=yes
RestartApplications=no
#ifdef Commands
ChangesEnvironment=yes
#endif
SetupIconFile={#AppRoot}\assets\{#Slug}.ico
OutputDir={#OutputDir}
OutputBaseFilename={#Slug}-windows-{#Architecture}-setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Files]
Source: "{#PackageDir}\*"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
#ifdef ShortcutId
Name: "{userprograms}\{#Name}"; Filename: "{app}\{#Window}.exe"; WorkingDir: "{app}"; AppUserModelID: "{#ShortcutId}"
#else
Name: "{userprograms}\{#Name}"; Filename: "{app}\{#Window}.exe"; WorkingDir: "{app}"
#endif

[Run]
Filename: "{app}\{#Window}.exe"; Description: "Open {#Name}"; Flags: nowait postinstall skipifsilent
#ifdef AfterInstall
Filename: "{app}\{#Slug}.exe"; Parameters: "{#AfterInstall}"; StatusMsg: "{#AfterInstallText}"; Flags: runhidden
#endif

#ifdef Commands
; Puts the folder on the user's PATH. The uninstaller takes out only what the setup added.
[Code]
const
  EnvKey = 'Environment';
  InstallKey = 'Software\{#RegistryKey}\Installer';
  PathEntryName = 'OwnedPathEntry';
  PathAbsentName = 'OriginalPathAbsent';

function PopPathEntry(var Entries: String): String;
var
  Separator: Integer;
begin
  Separator := Pos(';', Entries);
  if Separator > 0 then begin
    Result := Copy(Entries, 1, Separator - 1);
    Delete(Entries, 1, Separator);
  end else begin
    Result := Entries;
    Entries := '';
  end;
end;

function ComparablePath(Entry: String): String;
begin
  Entry := Trim(Entry);
  if Length(Entry) >= 2 then
    if (Entry[1] = '"') and (Entry[Length(Entry)] = '"') then
      Entry := Copy(Entry, 2, Length(Entry) - 2);
  Result := RemoveBackslashUnlessRoot(Entry);
end;

procedure AddToUserPath;
var
  AppDir, UserPath, Remaining, Entry: String;
  OriginalPathAbsent: Boolean;
begin
  AppDir := ExpandConstant('{app}');
  OriginalPathAbsent := not RegValueExists(HKCU, EnvKey, 'Path');
  if not RegQueryStringValue(HKCU, EnvKey, 'Path', UserPath) then
    UserPath := '';
  Remaining := UserPath;
  while Remaining <> '' do begin
    Entry := PopPathEntry(Remaining);
    if CompareText(ComparablePath(Entry), ComparablePath(AppDir)) = 0 then
      Exit;
  end;

  if UserPath <> '' then
    UserPath := UserPath + ';';
  if OriginalPathAbsent and
    not RegWriteDWordValue(HKCU, InstallKey, PathAbsentName, 1) then
    RaiseException('Could not record that the original user PATH was absent.');
  if not RegWriteStringValue(HKCU, InstallKey, PathEntryName, AppDir) then begin
    RegDeleteValue(HKCU, InstallKey, PathAbsentName);
    RaiseException('Could not record the {#Name} user PATH entry.');
  end;
  if not RegWriteStringValue(HKCU, EnvKey, 'Path', UserPath + AppDir) then begin
    RegDeleteValue(HKCU, InstallKey, PathEntryName);
    RegDeleteValue(HKCU, InstallKey, PathAbsentName);
    RaiseException('Could not add {#Name} to the user PATH.');
  end;
end;

procedure RemoveFromUserPath;
var
  AppDir, UserPath: String;
  EntryStart, EntryLength: Integer;
begin
  if not RegQueryStringValue(HKCU, InstallKey, PathEntryName, AppDir) then
    Exit;
  if RegQueryStringValue(HKCU, EnvKey, 'Path', UserPath) then begin
    EntryStart := Pos(';' + LowerCase(AppDir) + ';', ';' + LowerCase(UserPath) + ';');
    EntryLength := Length(AppDir);
    if EntryStart > 0 then begin
      if EntryStart > 1 then
        Delete(UserPath, EntryStart - 1, EntryLength + 1)
      else
        Delete(UserPath, EntryStart, EntryLength + 1);
      if (UserPath = '') and RegValueExists(HKCU, InstallKey, PathAbsentName) then begin
        if not RegDeleteValue(HKCU, EnvKey, 'Path') then
          RaiseException('Could not restore the original user environment.');
      end else if not RegWriteStringValue(HKCU, EnvKey, 'Path', UserPath) then
        RaiseException('Could not remove {#Name} from the user PATH.');
    end;
  end;
  RegDeleteValue(HKCU, InstallKey, PathEntryName);
  RegDeleteValue(HKCU, InstallKey, PathAbsentName);
  RegDeleteKeyIfEmpty(HKCU, InstallKey);
  RegDeleteKeyIfEmpty(HKCU, 'Software\{#RegistryKey}');
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ExistingPath: String;
begin
  Result := '';
  if Pos(';', ExpandConstant('{app}')) > 0 then
    Result := 'Install {#Name} in a folder whose path does not contain a semicolon.'
  else if RegValueExists(HKCU, EnvKey, 'Path') and
    not RegQueryStringValue(HKCU, EnvKey, 'Path', ExistingPath) then
    Result := 'The existing user PATH is not a readable string.';
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then AddToUserPath;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then RemoveFromUserPath;
end;
#endif

#define More AppRoot + "\packaging\windows\setup.iss"
#if FileExists(More)
[Messages]
; This ends the code above, where a line like this one is a mistake.
  #include More
#endif
