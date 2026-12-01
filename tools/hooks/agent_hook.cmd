@echo off
rem pbip-kit safety checks for VS Code Copilot on Windows (v1.13.2): find Python, then run tools\hooks\agent_hook.py.
rem Exit 2 blocks the step; when the check cannot run it says the exact cause and the fix, and still blocks.
setlocal
set "PBIK_PY="
where python 1>NUL 2>NUL && set "PBIK_PY=python"
if not defined PBIK_PY where py 1>NUL 2>NUL && set "PBIK_PY=py -3"
if not defined PBIK_PY (
  1>&2 echo The kit's safety check stopped this step: Python was not found on PATH, so the check can't run. Fix: install Python 3.10 or newer ^(or ask IT^), tick "Add python.exe to PATH", then start a new chat.
  exit /b 2
)
%PBIK_PY% "%~dp0agent_hook.py" %*
set "RC=%ERRORLEVEL%"
if "%RC%"=="0" exit /b 0
if "%RC%"=="2" exit /b 2
1>&2 echo The kit's safety check stopped this step: Python failed while running it ^(exit %RC%^). Fix: say "check my setup" in the chat.
exit /b 2
