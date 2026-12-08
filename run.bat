@echo off
rem Chay Chao Editor. Keo tha file PDF len file nay hoac chay truc tiep.
cd /d "%~dp0"
python main.py %*
if errorlevel 1 pause
