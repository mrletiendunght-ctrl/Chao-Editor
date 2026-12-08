' Mở PDF Editor không hiện cửa sổ cmd. Nhấp đúp file này để chạy.
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = fso.GetParentFolderName(WScript.ScriptFullName)
sh.Run "pyw main.py", 0, False
