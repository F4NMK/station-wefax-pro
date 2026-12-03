@echo off
rem Station WEFAX PRO - lanceur universel (Windows).
rem Ouvre l'interface choisie dans Affichage - Interface au demarrage (Qt par defaut, Tkinter si PySide6 manque).
rem Cherche un Python 3.13 ou 3.12 qui a numpy (lanceur "py" de python.org), sinon "python" du PATH.
rem Options : --tk ou --qt pour forcer une interface une seule fois.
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
