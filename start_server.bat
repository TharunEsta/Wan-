@echo off
cd /d "C:\Users\APPLE\Downloads\Wan whatsapp model localhost"
uvicorn server_wan:app --host 0.0.0.0 --port 5003
