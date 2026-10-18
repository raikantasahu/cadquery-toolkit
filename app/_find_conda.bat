@echo off
rem Shared by the .bat launchers: sets CONDA_EXE in the caller's environment, so
rem they work from a plain process (no conda on PATH). Keeps a CONDA_EXE already
rem set, else looks in the usual installs. Usage, after the caller's setlocal:
rem     call "%~dp0_find_conda.bat" <caller-name> || exit /b 1
rem No setlocal here: CONDA_EXE must reach the caller.

if not defined CONDA_EXE (
    for %%D in ("%USERPROFILE%\miniforge3" "%USERPROFILE%\miniconda3" "%USERPROFILE%\anaconda3" "%LOCALAPPDATA%\miniforge3" "%ProgramData%\miniforge3" "%ProgramData%\miniconda3") do (
        if not defined CONDA_EXE if exist "%%~D\Scripts\conda.exe" set "CONDA_EXE=%%~D\Scripts\conda.exe"
    )
)
if not defined CONDA_EXE (
    echo %~1: conda not found. Set CONDA_EXE to conda.exe, or install Miniforge. 1>&2
    exit /b 1
)
exit /b 0
