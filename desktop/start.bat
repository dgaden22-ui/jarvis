@echo off
chcp 65001 >nul
title J.A.R.V.I.S.
cd /d "%~dp0"

rem ---------- ищем Python ----------
set "PY="
py -3 --version >nul 2>nul && set "PY=py -3"
if not defined PY (
    python --version >nul 2>nul && set "PY=python"
)
if not defined PY goto nopython

rem ---------- первый запуск: создаём окружение ----------
if exist ".venv\Scripts\python.exe" goto deps
echo.
echo  Первый запуск: устанавливаю компоненты, это займёт 1-2 минуты...
echo.
%PY% -m venv .venv
if errorlevel 1 goto venvfail

:deps
if not exist "config.json" copy /y "config.example.json" "config.json" >nul
if not exist "keys.env" copy /y "keys.env.example" "keys.env" >nul
rem ---------- ставим недостающие компоненты (если всё есть - пара секунд) ----------
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 goto pipfail
rem необязательные компоненты (распознавание голосовых) — ошибка не мешает запуску
if exist "requirements-optional.txt" ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements-optional.txt >nul 2>nul
rem обновляем бесплатный голос Microsoft (его сервис иногда меняется); без интернета просто пропускаем
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -U edge-tts >nul 2>nul

".venv\Scripts\python.exe" server.py
echo.
echo  Сервер Джарвиса в этом окне остановлен.
pause
exit /b

:nopython
echo.
echo  Python не найден.
echo  Сейчас откроется сайт python.org - скачайте и установите Python.
echo  ВАЖНО: в установщике поставьте галочку "Add python.exe to PATH".
echo  Потом снова запустите start.bat
echo.
start "" https://www.python.org/downloads/windows/
pause
exit /b

:venvfail
echo.
echo  Не удалось создать окружение Python. Переустановите Python с python.org
pause
exit /b

:pipfail
echo.
echo  Не удалось установить компоненты. Проверьте интернет и запустите start.bat ещё раз.
pause
exit /b