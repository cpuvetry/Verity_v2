@echo off
echo === Building Verity + Verity_Setup ===
cd /d "%~dp0.."
echo Building from project root.
echo.

if not exist run_verity.py goto nofile
if not exist verity\app.py goto nofile
if not exist dev\run_setup.py goto nofile
if not exist dev\installer\setup_app.py goto nofile
if not exist emoji\Verity.webp goto noemoji
set ICONARG=
if exist icon.ico set ICONARG=--icon icon.ico

python -m pip install --upgrade -r requirements.txt -r requirements-voice.txt pyinstaller
if errorlevel 1 goto fail

echo.
echo --- Step 1/2: Verity.exe ---
python -m PyInstaller --noconfirm --clean --onefile --windowed --name Verity %ICONARG% --add-data "emoji;emoji" --collect-submodules groq --collect-submodules yt_dlp --collect-submodules ddgs --hidden-import PySide6.QtMultimediaWidgets --hidden-import PySide6.QtMultimedia --collect-submodules faster_whisper --collect-submodules piper --collect-all sounddevice run_verity.py
if errorlevel 1 goto fail
if not exist dist\Verity.exe goto fail

echo.
echo --- Step 2/2: Verity_Setup.exe ---
python -m PyInstaller --noconfirm --clean --onefile --windowed --name Verity_Setup %ICONARG% --add-data "emoji;emoji" --add-data "dist\Verity.exe;payload" --paths dev\installer dev\run_setup.py
if errorlevel 1 goto fail

echo.
echo DONE! Give your friend ONLY: dist\Verity_Setup.exe
pause
exit /b 0

:nofile
echo ERROR: project files not found. Run dev\build_exe.bat.
pause
exit /b 1

:noemoji
echo ERROR: folder emoji with the .webp files not found next to build.bat
pause
exit /b 1

:fail
echo.
echo Something went wrong. Read the error above.
pause
exit /b 1
