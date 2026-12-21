[Setup]
AppName=Void Server Manager
AppVersion=1.0.0
DefaultDirName={autopf}\Void Server Manager
DefaultGroupName=Void Server Manager
OutputDir=installer_out
OutputBaseFilename=VoidServerManager-Setup
Compression=lzma
SolidCompression=yes
WizardStyle=modern

[Files]
Source: "dist\VoidServerManager.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Void Server Manager"; Filename: "{app}\VoidServerManager.exe"
Name: "{autodesktop}\Void Server Manager"; Filename: "{app}\VoidServerManager.exe"

[Run]
Filename: "{app}\VoidServerManager.exe"; Description: "Void Server Manager starten"; Flags: nowait postinstall skipifsilent
