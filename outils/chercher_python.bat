@echo off
rem Station WEFAX PRO - recherche de Python, commune au lanceur et a la compilation (2.54.1).
rem Rend PYCMD (entre guillemets si c'est un chemin) : Python 3.12 ou plus recent, 64 bits. Vide si rien ne convient.
rem   call outils\chercher_python.bat            pour compiler (modules venv et ensurepip)
rem   call outils\chercher_python.bat lancer     pour lancer (bibliotheques numpy et PySide6)
rem   call outils\chercher_python.bat secours    pour lancer l'interface Tkinter (numpy seul)
rem Ordre, le premier qui convient vraiment est retenu (chacun est essaye, pas seulement trouve) :
rem   1. Python designe par l'operateur : variable STATION_WEFAX_PYTHON ;
rem   2. Python portable (WinPython...) dans le dossier du programme ou l'un des quatre dossiers au-dessus ;
rem   3. "python" du PATH, puis lanceur "py" ;
rem   4. Python installe sans PATH ni lanceur, Miniconda, Anaconda, Miniforge aux emplacements habituels.
rem Rien n'est installe ni modifie.
set "PYCMD="
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=false"
set "CP_MOD=venv, ensurepip, tkinter"
if /i "%~1"=="lancer" set "CP_MOD=numpy, PySide6"
if /i "%~1"=="secours" set "CP_MOD=numpy"
set "CP_TEST=import sys, %CP_MOD%; sys.exit(0 if sys.version_info[:2] >= (3, 12) and sys.maxsize > 2**32 else 1)"
if defined STATION_WEFAX_PYTHON call :essai "%STATION_WEFAX_PYTHON%"
for %%D in ("%~dp0.." "%~dp0..\.." "%~dp0..\..\.." "%~dp0..\..\..\.." "%~dp0..\..\..\..\..") do call :dossier "%%~fD"
if not defined PYCMD python -c "%CP_TEST%" >nul 2>nul && set "PYCMD=python"
for %%V in (3.13 3.12 3.14 3) do (
  if not defined PYCMD py -%%V -c "%CP_TEST%" >nul 2>nul && set "PYCMD=py -%%V"
)
if not defined PYCMD call :installes
set "CP_TEST="
set "CP_MOD="
exit /b 0

:dossier
if defined PYCMD exit /b 0
call :essai "%~1\python\python.exe"
call :essai "%~1\WinPython\python\python.exe"
for /d %%F in ("%~1\WPy64*" "%~1\WinPython*" "%~1\Python3*" "%~1\python-3*") do (
  call :essai "%%~fF\python\python.exe"
  call :essai "%%~fF\python.exe"
  for /d %%G in ("%%~fF\WPy64*" "%%~fF\python-3*") do (
    call :essai "%%~fG\python\python.exe"
    call :essai "%%~fG\python.exe"
  )
)
exit /b 0

:installes
for /d %%F in ("%LOCALAPPDATA%\Programs\Python\Python3*" "%LOCALAPPDATA%\Python\pythoncore-3*" "%ProgramFiles%\Python3*" "%SystemDrive%\Python3*") do call :essai "%%~fF\python.exe"
for %%B in ("%USERPROFILE%" "%LOCALAPPDATA%" "%ProgramData%" "%SystemDrive%") do (
  for %%N in (miniconda3 anaconda3 miniforge3) do call :essai "%%~B\%%N\python.exe"
)
exit /b 0

:essai
if defined PYCMD exit /b 0
if not exist "%~1" exit /b 0
"%~1" -c "%CP_TEST%" >nul 2>nul && set PYCMD="%~f1"
exit /b 0
