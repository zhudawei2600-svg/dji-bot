@echo off
title DJI Bot
cd /d "%~dp0"

where python >nul 2>&1
if %errorlevel% neq 0 (
    where py >nul 2>&1
    if %errorlevel% neq 0 (
        echo Python is not installed or not in PATH
        echo Please install Python from https://python.org
        pause
        exit /b 1
    )
    set "PYTHON=py"
) else (
    set "PYTHON=python"
)

%PYTHON% gui.py
pause
