@echo off
chcp 65001 >nul
setlocal

echo ============================================================
echo  MG_CommunicationTeam_Slack_alert (VMS Task 알림 Slack 자동화 - Python)
echo ============================================================

cd /d "%~dp0"
set "PYTHONPATH=%~dp0src;%PYTHONPATH%"

rem Prefer this project's own venv if one has been created next to this
rem .bat (see README "Setup"); otherwise fall back to whatever "python" is
rem first on PATH. This matters for unattended Task Scheduler execution,
rem where PATH may not be the same as an interactive login shell's.
set "PYTHON_EXE=%~dp0.venv\Scripts\python.exe"
if not exist "%PYTHON_EXE%" set "PYTHON_EXE=python"

"%PYTHON_EXE%" -m mg_comm_slack_alert.main
set "EXITCODE=%ERRORLEVEL%"

endlocal & exit /b %EXITCODE%
