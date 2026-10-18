@echo off
rem Windows counterpart of mesh_step_model.sh: run mesh_step_model.py in the
rem "cadquery" conda env, passing all arguments through. Works from a plain
rem process (no conda on PATH): finds conda via _find_conda.bat.
setlocal

call "%~dp0_find_conda.bat" mesh_step_model.bat || exit /b 1

"%CONDA_EXE%" run --no-capture-output -n cadquery python "%~dp0mesh_step_model.py" %*
exit /b %ERRORLEVEL%
