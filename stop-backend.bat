@echo off
cd /d "%~dp0backend"
echo Stopping backend server...
taskkill /FI "WINDOWTITLE eq NovelFlow Backend*" /F > nul 2>&1
echo Backend stopped.
pause