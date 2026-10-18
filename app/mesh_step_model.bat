@echo off
rem Windows counterpart of mesh_step_model.sh: run mesh_step_model.py in the
rem "cadquery" conda env, passing all arguments through. Works from a plain
rem process (no conda on PATH): finds conda via CONDA_EXE or the usual installs.
setlocal

if not defined CONDA_EXE (
    for %%D in ("%USERPROFILE%\miniforge3" "%USERPROFILE%\miniconda3" "%USERPROFILE%\anaconda3" "%LOCALAPPDATA%\miniforge3" "%ProgramData%\miniforge3" "%ProgramData%\miniconda3") do (
        if not defined CONDA_EXE if exist "%%~D\Scripts\conda.exe" set "CONDA_EXE=%%~D\Scripts\conda.exe"
    )
)
if not defined CONDA_EXE (
    echo mesh_step_model.bat: conda not found. Set CONDA_EXE to conda.exe, or install Miniforge. 1>&2
    exit /b 1
)

"%CONDA_EXE%" run --no-capture-output -n cadquery python "%~dp0mesh_step_model.py" %*
exit /b %ERRORLEVEL%
