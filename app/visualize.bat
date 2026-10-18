@echo off
rem Windows launcher: open the 3D viewer (visualize.py) in the "cadquery" conda
rem env, passing all arguments through; with no file it asks for one. Double-click
rem it, drop a file on it, or run it from cmd.
rem Works from a plain process (no conda on PATH): finds conda via
rem _find_conda.bat. The console window stays open on failure so the error can
rem be read.
setlocal

call "%~dp0_find_conda.bat" visualize.bat || (pause & exit /b 1)

"%CONDA_EXE%" run --no-capture-output -n cadquery python "%~dp0visualize.py" %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" pause
exit /b %RC%
