@echo off
title Von - launch simulation + viewer
rem One double-click: starts the realtime gateway, then the 3D viewer.
rem Works with Smart App Control ON: every binary in the chain is signed
rem (cmd.exe, python.org python.exe, signed Godot editor). The only blocked
rem artifact is the UNSIGNED export dist/VonViewer.exe - not used here.

set "VON_DIR=%~dp0"
set "GODOT=C:\Users\User\Tools\godot\editor\Godot_v4.7.2-stable_win64.exe"
set "PY=%VON_DIR%.venv\Scripts\python.exe"

rem ---- AI runtime gate (§58.9): the summary chat + the agents panel ----
rem The owner's launcher enables the AI runtime so the "ЧАТ С АГЕНТОМ (ИИ)"
rem button in the Godot summary works out of the box. The gate stays an
rem owner choice per run (§58.5): remove this line to fly the fleet with
rem the AI layer fully OFF (byte-identical kernel, no thoughts).
set "VON_AI_RUNTIME=1"

rem ---- Seeded galaxy mode (N24, opt-in): a generated star field ----
rem Uncomment BOTH lines to launch the fleet in a seeded generated galaxy
rem (dozens of star systems by galactic occurrence statistics; Sol stays
rem real). Same seed = same field, byte-identical (docs/TZ-UNIVERSE-REALISM
rem section 4). VON_GALAXY_STARS: how many systems to generate (4..200).
rem set "VON_GALAXY_SEED=777"
rem set "VON_GALAXY_STARS=32"

rem ---- 1) gateway: reuse if already running ----
powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8765/api/health -TimeoutSec 2 | Out-Null; exit 0 } catch { exit 1 }" >nul 2>&1
if errorlevel 1 (
    echo Starting simulation gateway ...
    start "vnp-sim gateway" /min "%PY%" -m vnp_sim gateway --seed 42 --tps 20 --bots 3
    rem 5s warm-up (ping is used as the delay: portable even with Git on PATH)
    ping -n 6 127.0.0.1 >nul
) else (
    echo Gateway already running - reusing it.
)

rem ---- 2) viewer via the SIGNED Godot editor ----
echo Starting 3D viewer ...
start "" "%GODOT%" --path "%VON_DIR%client_godot"

echo.
echo  Camera:  wheel = zoom,  right-drag = orbit,  middle-drag = pan,  Q/E = rotate
echo  To STOP the simulation: close the minimized "vnp-sim gateway" window
echo  or run stop_von.bat
echo.
echo  This window closes in a few seconds ...
ping -n 6 127.0.0.1 >nul
exit /b 0
