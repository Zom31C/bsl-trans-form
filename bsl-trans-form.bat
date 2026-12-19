@echo off
setlocal
set "PYTHONPATH=%~dp0;%PYTHONPATH%"
if exist "%~dp0.venv\Scripts\python.exe" (
    "%~dp0.venv\Scripts\python.exe" -m bsl_trans_form %*
) else (
    py -3 -m bsl_trans_form %*
)
exit /b %errorlevel%
