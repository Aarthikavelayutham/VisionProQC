#!/bin/bash

echo "==================================================="
echo "     Starting Industrial AI System (Mac)"
echo "==================================================="
echo ""

# Start backend in the background
echo "[1/2] Starting Backend (FastAPI)..."
cd backend
source venv_mac/bin/activate
python3 -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000 &
BACKEND_PID=$!
cd ..

# Start frontend
echo "[2/2] Starting Frontend (React Dashboard)..."
cd frontend
npm run dev &
FRONTEND_PID=$!
cd ..

echo ""
echo "Both services are running in the background."
echo "Backend: http://localhost:8000"
echo "Frontend: http://localhost:5173"
echo "Press Ctrl+C to stop both services."
echo ""

# Wait for Ctrl+C to stop both services
trap "echo 'Stopping services...'; kill $BACKEND_PID $FRONTEND_PID; exit" INT
wait
