#ifndef StageDir
  #error StageDir is required
#endif
#ifndef ReleaseDir
  #error ReleaseDir is required
#endif
#ifndef ProductVersion
  #define ProductVersion "0.1.0"
#endif

[Setup]
AppId={{C429CD7A-15E6-49A6-B725-ADC1A1A17ACC}
AppName=ReviewForge
AppVersion={#ProductVersion}
AppPublisher=ReviewForge
AppPublisherURL=https://xuyuchen231-stack.github.io/ReviewForge/
AppSupportURL=https://github.com/xuyuchen231-stack/ReviewForge/issues
DefaultDirName={localappdata}\Programs\ReviewForge
DefaultGroupName=ReviewForge
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
MinVersion=10.0.17763
OutputDir={#ReleaseDir}
OutputBaseFilename=ReviewForge-Setup-x64
UninstallDisplayIcon={app}\ReviewForge.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Files]
Source: "{#StageDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\ReviewForge"; Filename: "{app}\ReviewForge.exe"

[Run]
Filename: "{app}\ReviewForge.exe"; Description: "Open ReviewForge"; Flags: nowait postinstall skipifsilent
