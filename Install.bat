@echo off
chcp 65001 >nul
title Встановлення Веріті
cd /d "%~dp0"
echo.
echo === Встановлення Веріті ===
echo.
where python >nul 2>&1
if errorlevel 1 goto nopython
python -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)"
if errorlevel 1 goto nopython

echo [1/4] Створюю окреме середовище...
python -m venv .venv
if errorlevel 1 goto fail

echo [2/4] Встановлюю основні пакети (кілька хвилин)...
.venv\Scripts\python -m pip install --upgrade pip >nul
.venv\Scripts\python -m pip install -r requirements.txt
if errorlevel 1 goto fail

echo [3/4] Встановлюю голос (по одному пакету, щоб бачити, що саме не встало)...
python --version
setlocal enabledelayedexpansion
set FAILED=
for %%P in (numpy sounddevice faster-whisper piper-tts) do (
  .venv\Scripts\python -m pip install %%P >> install_log.txt 2>&1
  if errorlevel 1 (echo   НЕ ВСТАЛО: %%P & set FAILED=!FAILED! %%P) else (echo   ок: %%P)
)
if defined FAILED (
  echo.
  echo Не встали:!FAILED!. Деталі в install_log.txt. Надішли цей файл розробнику.
  echo Решта програми працюватиме, голосу може не бути.
) else (
  .venv\Scripts\python -m verity.voice.setup
  if errorlevel 1 echo Голоси не завантажились. В чаті Веріті напиши: /voice install
)
endlocal

echo [4/4] Роблю ярлик на робочому столі...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0make_shortcut.ps1"
if errorlevel 1 (echo Ярлик не створився, запускай через Verity.bat) else (echo Ярлик Verity створено на робочому столі.)

echo.
echo ГОТОВО! Запускай ярлик "Verity" на робочому столі (або Verity.bat).
pause
exit /b 0

:nopython
echo Потрібен Python 3.10 або новіший: https://www.python.org/downloads/
echo При встановленні постав галочку "Add python.exe to PATH", потім запусти Install.bat ще раз.
start https://www.python.org/downloads/
pause
exit /b 1

:fail
echo.
echo Щось пішло не так. Прочитай помилку вище.
pause
exit /b 1
