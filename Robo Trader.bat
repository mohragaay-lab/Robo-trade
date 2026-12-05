@echo off
rem Double-click to open Robo Trader. Keep this window open on trading days.
cd /d "%~dp0"
title Robo Trader (keep this window open)
uv run robotrader app
pause
