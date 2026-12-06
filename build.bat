@echo off
setlocal
cd /d "%~dp0"
call install.bat
if errorlevel 1 exit /b 1
.venv\Scripts\python.exe -m pip install -r requirements-build.txt
if errorlevel 1 goto fail
.venv\Scripts\python.exe -m unittest discover -s tests -v
if errorlevel 1 goto fail
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --windowed --onedir --name Masterguard_UPS_Service_Tool --hidden-import serial.tools.list_ports main.py
if errorlevel 1 goto fail
echo Build complete: dist\Masterguard_UPS_Service_Tool\Masterguard_UPS_Service_Tool.exe
echo Distribute the entire dist\Masterguard_UPS_Service_Tool directory.
pause
exit /b 0
:fail
echo Build failed.
pause
exit /b 1
