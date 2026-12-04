@echo off
title Von - stop simulation + viewer
rem Stops the Von viewer and the simulation gateway (port 8765 owner only).

for /f "tokens=5" %%P in ('netstat -ano ^| findstr /C:":8765" ^| findstr /C:"LISTENING"') do taskkill /F /PID %%P
taskkill /F /IM Godot_v4.7.2-stable_win64.exe >nul 2>&1
echo Von stopped.
timeout /t 3 >nul
