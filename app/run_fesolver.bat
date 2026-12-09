@echo off
rem Windows counterpart of run_fesolver.sh: run the fesolver CLI in the
rem "fesolver" conda env, passing all arguments through. Works from a plain
rem process (no conda on PATH): finds conda via _find_conda.bat.
setlocal

call "%~dp0_find_conda.bat" run_fesolver.bat || exit /b 1

"%CONDA_EXE%" run --no-capture-output -n fesolver fesolver %*
exit /b %ERRORLEVEL%
