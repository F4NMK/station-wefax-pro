@echo off
rem Station WEFAX PRO - lanceur universel (Windows).
rem Ouvre l'interface Qt (seule interface maintenue depuis la 2.30.0 ; PySide6 requis : requirements-qt.txt).
rem Cherche un Python 3.13 ou 3.12 qui a numpy (lanceur "py" de python.org), sinon "python" du PATH.
rem Option : --tk ouvre l'interface Tkinter historique (secours, non maintenue).
cd /d "%~dp0"
set "PYCMD="
for %%V in (3.13 3.12) do (
  if not defined PYCMD (
    py -%%V -c "import numpy" >nul 2>nul && set "PYCMD=py -%%V"
  )
)
if not defined PYCMD set "PYCMD=python"
%PYCMD% "%~dp0station_wefax_pro_qt.py" %*
if errorlevel 1 pause
