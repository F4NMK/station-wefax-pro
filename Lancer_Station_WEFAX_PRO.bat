@echo off
rem Station WEFAX PRO - lanceur universel (Windows).
rem Ouvre l'interface Qt (seule interface maintenue depuis la 2.30.0 ; PySide6 requis : requirements-qt.txt).
rem Cherche un Python qui a les bibliotheques, portable ou installe : voir outils\chercher_python.bat.
rem Option : --tk ouvre l'interface Tkinter historique (secours, non maintenue).
cd /d "%~dp0"
call "%~dp0outils\chercher_python.bat" lancer
if not defined PYCMD call "%~dp0outils\chercher_python.bat" secours
if not defined PYCMD python -c "import numpy" >nul 2>nul && set "PYCMD=python"
if not defined PYCMD goto :manque
%PYCMD% "%~dp0station_wefax_pro_qt.py" %*
if errorlevel 1 pause
exit /b

:manque
call "%~dp0outils\chercher_python.bat"
echo.
if defined PYCMD (
  echo Python est la, mais pas les bibliotheques du programme. Dans une invite de commandes, avec Internet :
  echo.
  echo   cd /d "%~dp0"
  echo   %PYCMD% -m pip install -r requirements.txt -r requirements-qt.txt
) else (
  echo Aucun Python 3.12 ou plus recent, 64 bits, n'a ete trouve, ni installe ni portable dans les dossiers voisins.
  echo Installez celui de python.org, ou posez un Python portable a cote du dossier du programme,
  echo ou indiquez-le :  set "STATION_WEFAX_PYTHON=C:\chemin\python.exe"
  echo Sans Python, la version compilee ^(StationWEFAXPro.exe^) convient.
)
echo.
pause
exit /b 1
