@echo off
setlocal
pushd "%~dp0" || exit /b 1
echo Installing MyMe models and tools into your user account. This requires internet access.
py -3.11 engine\prepare.py
if errorlevel 1 goto failed
if not exist "bin\windows\myme.exe" (
    echo Runtime ready. Build the desktop app with scripts\build-windows.ps1.
    pause
    popd
    exit /b 0
)
echo Testing speech and chat with generated audio. No microphone or speaker access.
start "" /wait "bin\windows\myme-engine.exe" --check-voice
set "result=%errorlevel%"
if not "%result%"=="0" (
    echo Voice check failed with code %result%.
    goto failed
)
echo Voice check passed. Hold the red button to talk.
start "" "bin\windows\myme.exe"
popd
exit /b 0
:failed
echo See README.md for prerequisites and diagnostics.
pause
popd
exit /b 1
