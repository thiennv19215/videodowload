@echo off
title Video Downloader Service (Port 8001)
echo ====================================================
echo  Khoi dong Centralized Video Downloader API
echo ====================================================
python -m uvicorn main:app --host 0.0.0.0 --port 8001 --reload
pause
