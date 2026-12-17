; Inno Setup script. Build with:  powershell -ExecutionPolicy Bypass -File packaging\build-installer.ps1
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{51709299-B907-45FA-8DBB-C78183739180}
AppName=Route Pacing Planner
AppVersion={#AppVersion}
AppPublisher=0094994
DefaultDirName={autopf}\Route Pacing Planner
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=RoutePacingPlanner-Setup-{#AppVersion}
SetupIconFile=route-pacing-planner.ico
UninstallDisplayIcon={app}\RoutePacingPlanner.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; If the app is running, Setup offers to close it first (the app's single-instance lock).
AppMutex=Local\RoutePacingPlanner
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; Flags: unchecked

[Files]
Source: "..\dist\RoutePacingPlanner\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Route Pacing Planner"; Filename: "{app}\RoutePacingPlanner.exe"
Name: "{autodesktop}\Route Pacing Planner"; Filename: "{app}\RoutePacingPlanner.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\RoutePacingPlanner.exe"; Description: "Open Route Pacing Planner"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{userappdata}\RoutePacingPlanner');
    if DirExists(DataDir) and (not UninstallSilent) then
      if MsgBox('Also delete your saved runs and settings?' + #13#10 + #13#10 + DataDir,
                mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(DataDir, True, True, True);
  end;
end;
