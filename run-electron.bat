@echo off
cd /d "%~dp0frontend"
echo Starting Frontend with Electron (npm run electron:dev)...
start "NovelFlow Electron" cmd /c "npm run electron:dev"