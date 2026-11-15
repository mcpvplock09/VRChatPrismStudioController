#define AppName "VRChat Prism Studio Controller"
#define AppVersion "2.2.0"
#define AppPublisher "VRChat Prism Studio Controller"
#define AppExeName "VRChatPrismStudioController.exe"

[Setup]
AppId={{B6E2A8A7-4085-4C5A-9E51-90C9F57D8DF3}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
VersionInfoVersion={#AppVersion}
VersionInfoProductVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\VRChatPrismStudioController
DefaultGroupName={#AppName}
UninstallDisplayIcon={app}\{#AppExeName}
UninstallDisplayName={#AppName}
OutputDir=..\dist\installer
OutputBaseFilename=VRChatPrismStudioController-{#AppVersion}-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile=..\build\logo.ico
WizardImageFile=..\build\wizard-large.bmp
WizardSmallImageFile=..\build\wizard-small.bmp
CloseApplications=yes
RestartApplications=no
DisableProgramGroupPage=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "japanese"; MessagesFile: "compiler:Languages\Japanese.isl"
Name: "chinesesimplified"; MessagesFile: "languages\ChineseSimplified.isl"
Name: "chinesetraditional"; MessagesFile: "languages\ChineseTraditional.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\VRChatPrismStudioController\*"; DestDir: "{app}"; Excludes: "config.json,plugin-data\*"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\README*.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion

[Dirs]
Name: "{app}\model"
Name: "{app}\plugin-data"

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExeName}"; WorkingDir: "{app}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(AppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  RemoveUserData: Integer;
begin
  if CurUninstallStep = usUninstall then
  begin
    if UninstallSilent then
      Exit;
    RemoveUserData := MsgBox(
      'Remove configuration and user models as well?' + #13#10 +
      'Default: No. Choosing Yes deletes config.json, plugin-data, and the model folder.',
      mbConfirmation,
      MB_YESNO or MB_DEFBUTTON2
    );
    if RemoveUserData = IDYES then
    begin
      DeleteFile(ExpandConstant('{app}\config.json'));
      DelTree(ExpandConstant('{app}\plugin-data'), True, True, True);
      DelTree(ExpandConstant('{app}\model'), True, True, True);
    end;
  end;
end;
