@echo off
rem EMERGENCY STOP: blocks all future runs and cancels today's open robo orders.
cd /d "%~dp0\.."
uv run robotrader stop
pause
