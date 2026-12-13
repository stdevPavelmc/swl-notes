; SPDX-License-Identifier: GPL-3.0-or-later
; SWL Notes installer (Inno Setup 6). Built by windows/build.py, which passes the defines below.
;
; Updates: running a newer setup over an installed SWL Notes updates it in place (same AppId,
; same folder, the running app is closed first, the program files are replaced completely). The
; data folder (%LOCALAPPDATA%\swl-notes) is never touched, also not by the uninstaller.
; Silent update: swl-notes-<version>-windows-x64-setup.exe /SILENT /CLOSEAPPLICATIONS

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef NumericVersion
  #define NumericVersion "0.0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\build\windows\dist\swl-notes"
#endif
#ifndef OutputDir
  #define OutputDir "..\build\windows\out"
#endif
#ifndef OutputBase
  #define OutputBase "swl-notes-windows-x64-setup"
#endif
#ifndef IconFile
  #define IconFile "..\build\windows\swl-notes.ico"
#endif
#ifndef RepoDir
  #define RepoDir ".."
#endif

[Setup]
; Never change the AppId: it is how a new version finds and updates the installed one.
AppId={{6F1C3A52-8B7D-4E2A-9C41-5D0E7B3A9F26}
AppName=SWL Notes
AppVersion={#AppVersion}
AppVerName=SWL Notes {#AppVersion}
AppPublisher=Pavel Milanes, CO7WT
AppPublisherURL=https://github.com/stdevPavelmc/swl-notes
AppSupportURL=https://github.com/stdevPavelmc/swl-notes/wiki
AppUpdatesURL=https://github.com/stdevPavelmc/swl-notes/releases
VersionInfoVersion={#NumericVersion}
VersionInfoProductVersion={#NumericVersion}
; Per-user install without administrator rights (%LOCALAPPDATA%\Programs\SWL Notes); the user may
; choose an install for all users instead.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
DefaultDirName={autopf}\SWL Notes
DefaultGroupName=SWL Notes
DisableProgramGroupPage=yes
UsePreviousAppDir=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
CloseApplications=yes
RestartApplications=no
LicenseFile={#RepoDir}\LICENSE
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\swl-notes.exe
UninstallDisplayName=SWL Notes
OutputDir={#OutputDir}
OutputBaseFilename={#OutputBase}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; An update replaces the program completely, so no file of the old version is left behind.
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\hamlib"
Type: filesandordirs; Name: "{app}\ffmpeg"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\SWL Notes"; Filename: "{app}\swl-notes.exe"
Name: "{autodesktop}\SWL Notes"; Filename: "{app}\swl-notes.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\swl-notes.exe"; Description: "{cm:LaunchProgram,SWL Notes}"; Flags: nowait postinstall skipifsilent
