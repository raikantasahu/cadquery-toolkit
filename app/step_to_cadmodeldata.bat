@echo off
rem Windows counterpart of step_to_cadmodeldata.sh: run step_to_cadmodeldata.py
rem in the "cadquery" conda env, passing all arguments through. Works from a plain
rem process (no conda on PATH): finds conda via _find_conda.bat.
setlocal

call "%~dp0_find_conda.bat" step_to_cadmodeldata.bat || exit /b 1

"%CONDA_EXE%" run --no-capture-output -n cadquery python "%~dp0step_to_cadmodeldata.py" %*
exit /b %ERRORLEVEL%
