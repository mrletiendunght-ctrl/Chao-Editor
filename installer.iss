; File cài đặt Chao Editor (Inno Setup 6). Cài cho người dùng hiện tại, không cần quyền admin.
; Tạo bằng build_release.ps1, hoặc: ISCC /DAppVersion=1.1 installer.iss
#ifndef AppVersion
  #define AppVersion "1.0"
#endif

[Setup]
AppId={{7F3C1E5A-6B2D-4C8E-9A41-D2E7B05C9F13}
AppName=Chao Editor
AppVersion={#AppVersion}
AppPublisher=Chao Editor
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\Chao Editor
DisableDirPage=yes
DisableProgramGroupPage=yes
DefaultGroupName=Chao Editor
OutputDir=dist
OutputBaseFilename=Chao-Editor-Setup
Compression=lzma2
SolidCompression=yes
CloseApplications=force
UninstallDisplayIcon={app}\Chao Editor.exe

[Files]
Source: "dist\Chao Editor.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Chao Editor"; Filename: "{app}\Chao Editor.exe"
Name: "{userdesktop}\Chao Editor"; Filename: "{app}\Chao Editor.exe"

[Run]
; Không có skipifsilent: khi tự cập nhật (cài im lặng) phần mềm được mở lại.
Filename: "{app}\Chao Editor.exe"; Description: "Mở Chao Editor"; Flags: nowait postinstall
