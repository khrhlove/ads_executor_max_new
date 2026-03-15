@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
cd /d "%~dp0"

uv run max_run.py
pause
