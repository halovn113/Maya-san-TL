@echo off
cd /d "%~dp0backend"
echo Starting Backend (FastAPI on port 8000)...
start "NovelFlow Backend" cmd /c "pip install -r requirements.txt > nul 2>&1 && python main.py"
timeout /t 2 > nul
cd /d "%~dp0frontend"
echo Starting Frontend (Vite on port 5173)...
start "NovelFlow Frontend" cmd /c "npm run dev"
echo Done! Both servers should be running.
echo Backend: http://localhost:8000
echo Frontend: http://localhost:5173