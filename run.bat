@echo off
title Video Downloader Fullstack (API: 8001 | Web: 3000)
echo ====================================================
echo  Khoi dong Video Downloader Chay Song Song 2 App
echo  - Backend API:  http://localhost:8001 (Docs: /docs)
echo  - Frontend Web: http://localhost:3000 (Next.js)
echo ====================================================

start "Backend API (FastAPI :8001)" cmd /k "python -m uvicorn main:app --host 0.0.0.0 --port 8001 --reload"
start "Frontend Web (Next.js :3000)" cmd /k "pnpm --filter web dev"

echo.
echo ====================================================
echo  Ca 2 app da duoc khoi chay song song trong 2 cua so!
echo  - Mo trinh duyet truy cap: http://localhost:3000
echo ====================================================
echo.
timeout /t 5
