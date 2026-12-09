@echo off
REM Double-click this once. It puts a "Membrane" icon on the Desktop.
cd /d "%~dp0"
set PYW=
if exist "venv\Scripts\pythonw.exe" set PYW=%~dp0venv\Scripts\pythonw.exe
if exist ".venv\Scripts\pythonw.exe" set PYW=%~dp0.venv\Scripts\pythonw.exe
if "%PYW%"=="" (
  echo No virtual environment found. Follow the setup steps in the README first.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\Membrane.lnk'); $s.TargetPath='%PYW%'; $s.Arguments='main_window.py'; $s.WorkingDirectory='%~dp0'; $s.IconLocation='%~dp0icon.ico'; $s.Description='Grosman Lab Voltage Clamp Controller'; $s.Save()"
echo.
echo Done. Look for "Membrane" on the Desktop.
pause
