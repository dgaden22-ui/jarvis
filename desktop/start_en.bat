@echo off
rem First start in English: creates config.json with English settings, then runs Jarvis as usual.
cd /d "%~dp0"
if not exist "config.json" copy /y "config.example.en.json" "config.json" >nul
call start.bat
