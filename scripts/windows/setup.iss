; package.ps1 gives Name, Slug, Guid, Publisher, PublisherUrl, Repository, AppRoot and the four below, and sometimes AfterInstall.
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
UninstallDisplayIcon={app}\{#Slug}.exe
PrivilegesRequired=lowest
ArchitecturesAllowed={#Allowed}
ArchitecturesInstallIn64BitMode={#Allowed}
CloseApplications=yes
RestartApplications=no
SetupIconFile={#AppRoot}\assets\{#Slug}.ico
OutputDir={#OutputDir}
OutputBaseFilename={#Slug}-windows-{#Architecture}-setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Files]
Source: "{#PackageDir}\*"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{userprograms}\{#Name}"; Filename: "{app}\{#Slug}.exe"; WorkingDir: "{app}"

[Run]
Filename: "{app}\{#Slug}.exe"; Description: "Open {#Name}"; Flags: nowait postinstall skipifsilent
#ifdef AfterInstall
Filename: "{app}\{#Slug}.exe"; Parameters: "{#AfterInstall}"; StatusMsg: "{#AfterInstallText}"; Flags: runhidden
#endif
