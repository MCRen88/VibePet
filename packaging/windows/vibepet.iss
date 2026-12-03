; Inno Setup script for VibePet Windows x64 Installer
#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif

[Setup]
AppId={{8C9E5A2F-4E7C-4D81-A9B2-3E4F8C6D1A2B}
AppName=VibePet
AppVersion={#AppVersion}
AppPublisher=VibePet
DefaultDirName={autopf}\VibePet
DefaultGroupName=VibePet
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\..\dist
OutputBaseFilename=VibePet-{#AppVersion}-windows-x64-setup
SetupIconFile=..\..\assets\icon.ico
Compression=lzma2/normal
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\VibePet.exe

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "ukrainian"; MessagesFile: "compiler:Languages\Ukrainian.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "autostart"; Description: "Start VibePet automatically at login"; GroupDescription: "Startup"; Flags: unchecked

[Files]
Source: "..\..\dist\VibePet\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\VibePet"; Filename: "{app}\VibePet.exe"
Name: "{group}\Uninstall VibePet"; Filename: "{uninstallexe}"
Name: "{autodesktop}\VibePet"; Filename: "{app}\VibePet.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "VibePet"; ValueData: """{app}\VibePet.exe"""; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\VibePet.exe"; Description: "{cm:LaunchProgram,VibePet}"; Flags: nowait postinstall skipifsilent
