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
; Báo cho Windows biết liên kết file đã đổi (mục "Open with", biểu tượng file PDF)
ChangesAssociations=yes

[Tasks]
Name: "macdinhpdf"; Description: "Dùng Chao Editor để mở file PDF (mở trang Ứng dụng mặc định của Windows để xác nhận)"

[Files]
; Bản --onedir: cả thư mục chương trình (Chao Editor.exe + _internal)
Source: "dist\Chao Editor\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion

[InstallDelete]
; Cập nhật từ bản cũ: xóa thư mục _internal cũ để không lẫn file của phiên bản trước
Type: filesandordirs; Name: "{app}\_internal"

[Registry]
; Đăng ký Chao Editor là phần mềm mở được file .pdf, cho người dùng hiện tại (HKA = HKCU vì cài không cần admin).
; Windows 10/11 không cho bộ cài tự đặt mặc định: người dùng xác nhận trong Cài đặt > Ứng dụng > Ứng dụng mặc định.
; Mọi khóa dưới đây được xóa khi gỡ cài đặt (uninsdeletekey / uninsdeletevalue).
Root: HKA; Subkey: "Software\Classes\ChaoEditor.PDF"; ValueType: string; ValueName: ""; ValueData: "Tài liệu PDF"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\ChaoEditor.PDF"; ValueType: string; ValueName: "FriendlyTypeName"; ValueData: "Tài liệu PDF"
Root: HKA; Subkey: "Software\Classes\ChaoEditor.PDF\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: """{app}\Chao Editor.exe"",0"
Root: HKA; Subkey: "Software\Classes\ChaoEditor.PDF\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\Chao Editor.exe"" ""%1"""
Root: HKA; Subkey: "Software\Classes\.pdf\OpenWithProgids"; ValueType: none; ValueName: "ChaoEditor.PDF"; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\Applications\Chao Editor.exe"; ValueType: string; ValueName: "FriendlyAppName"; ValueData: "Chao Editor"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\Applications\Chao Editor.exe\SupportedTypes"; ValueType: string; ValueName: ".pdf"; ValueData: ""
Root: HKA; Subkey: "Software\Classes\Applications\Chao Editor.exe\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\Chao Editor.exe"" ""%1"""
; Capabilities + RegisteredApplications: để Chao Editor có tên trong danh sách Ứng dụng mặc định.
; Khi gỡ chỉ xóa khóa con Capabilities, vì Software\ChaoEditor còn chứa cài đặt của phần mềm (QSettings).
Root: HKA; Subkey: "Software\ChaoEditor\Capabilities"; ValueType: string; ValueName: "ApplicationName"; ValueData: "Chao Editor"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\ChaoEditor\Capabilities"; ValueType: string; ValueName: "ApplicationDescription"; ValueData: "Xem và chỉnh sửa file PDF"
Root: HKA; Subkey: "Software\ChaoEditor\Capabilities"; ValueType: string; ValueName: "ApplicationIcon"; ValueData: """{app}\Chao Editor.exe"",0"
Root: HKA; Subkey: "Software\ChaoEditor\Capabilities\FileAssociations"; ValueType: string; ValueName: ".pdf"; ValueData: "ChaoEditor.PDF"
Root: HKA; Subkey: "Software\RegisteredApplications"; ValueType: string; ValueName: "Chao Editor"; ValueData: "Software\ChaoEditor\Capabilities"; Flags: uninsdeletevalue

[Icons]
Name: "{group}\Chao Editor"; Filename: "{app}\Chao Editor.exe"
Name: "{userdesktop}\Chao Editor"; Filename: "{app}\Chao Editor.exe"

[Run]
; Không có skipifsilent: khi tự cập nhật (cài im lặng) phần mềm được mở lại.
Filename: "{app}\Chao Editor.exe"; Description: "Mở Chao Editor"; Flags: nowait postinstall
; Mở trang Ứng dụng mặc định, lọc sẵn Chao Editor (Windows 11), để người dùng chọn nó cho .pdf.
; skipifsilent: khi tự cập nhật thì không mở trang này.
Filename: "ms-settings:defaultapps?registeredAppUser=Chao%20Editor"; Tasks: macdinhpdf; Flags: shellexec nowait skipifsilent
