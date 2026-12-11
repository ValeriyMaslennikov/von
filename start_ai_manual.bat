@echo off
title Von - AI manual loop (copy-paste, no tokens)
rem One double-click: starts the persistent MANUAL server so the owner
rem can drive the probe by hand through a chat with ANY external neural
rem network -- no API tokens.
rem NOTE (2026-12-11, sec. 58.9): the PRIMARY loop now lives in the Godot
rem summary ("CHAT WITH AGENT (AI)" button) -- no files at all. This
rem server is the BACKUP file-queue loop for CLI scenarios. The loop:
rem   1. copy runs/ai/<ship_id>/prompt.txt WHOLE into the external chat;
rem   2. paste its reply WHOLE (markdown fences are fine) into
rem      runs/ai/<ship_id>/answer.txt -- the server executes it;
rem   3. the next cycle refreshes prompt.txt with the new observation.
rem Step-by-step: docs/ai_manual_howto.md

set "VON_DIR=%~dp0"
set "PY=%VON_DIR%.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"

rem Same Python path layout as start_von.bat: the repo root on PYTHONPATH.
set "PYTHONPATH=%VON_DIR%"

echo Starting the AI MANUAL server (persistent sim + file queue) ...
echo Ship: ai-1, seed 20261211, one sim-hour per decision cycle.
echo The decision window is UNLIMITED (-1): take your time with the chat.
echo.
echo Queue folder: %VON_DIR%runs\ai\ai-1
echo   prompt.txt   -- copy THIS into the external chat
echo   answer.txt   -- paste the chat reply here (as is)
echo   session.log  -- the cycle journal
echo.
echo Stop: close this window (Ctrl+C also works).
echo.

"%PY%" scripts\ai_manual_server.py --cycles 1000 --stride 3600 --wait-seconds -1
pause
