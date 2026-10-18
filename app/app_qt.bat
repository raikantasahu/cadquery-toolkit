@echo off
rem Windows launcher: open the Qt GUI (app_qt.py) in the "cadquery" conda env.
rem Double-click it, or run it from cmd.
rem Works from a plain process (no conda on PATH): finds conda via
rem _find_conda.bat. The console window stays open on failure so the error can
rem be read.
setlocal

call "%~dp0_find_conda.bat" app_qt.bat || (pause & exit /b 1)

"%CONDA_EXE%" run --no-capture-output -n cadquery python "%~dp0app_qt.py"
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" pause
exit /b %RC%
