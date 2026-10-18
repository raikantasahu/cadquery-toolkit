@echo off
rem Windows launcher: open the 3D viewer (visualize.py) in the "cadquery" conda
rem env, passing all arguments through; with no file it asks for one. Double-click
rem it, drop a file on it, or run it from cmd. Works from a plain
rem process (no conda on PATH): finds conda via CONDA_EXE or the usual installs.
rem The console window stays open on failure so the error can be read.
setlocal

if not defined CONDA_EXE (
    for %%D in ("%USERPROFILE%\miniforge3" "%USERPROFILE%\miniconda3" "%USERPROFILE%\anaconda3" "%LOCALAPPDATA%\miniforge3" "%ProgramData%\miniforge3" "%ProgramData%\miniconda3") do (
        if not defined CONDA_EXE if exist "%%~D\Scripts\conda.exe" set "CONDA_EXE=%%~D\Scripts\conda.exe"
    )
)
if not defined CONDA_EXE (
    echo visualize.bat: conda not found. Set CONDA_EXE to conda.exe, or install Miniforge. 1>&2
    pause
    exit /b 1
)

"%CONDA_EXE%" run --no-capture-output -n cadquery python "%~dp0visualize.py" %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" pause
exit /b %RC%
