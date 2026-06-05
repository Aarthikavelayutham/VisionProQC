@echo off
echo ===================================================
echo      Starting Industrial AI System
echo ===================================================
echo.

echo [1/2] Starting Backend (FastAPI)...
start "AI Backend Server" cmd /k "cd backend && call venv\Scripts\activate.bat && python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000"

echo [2/2] Starting Frontend (React Dashboard)...
start "React Frontend" cmd /k "cd frontend && npm run dev"

echo.
echo Both services are starting in separate windows!
echo Once the React Frontend terminal shows "Local: http://localhost:5173",
echo you can access the dashboard in your browser.
echo.
pause
