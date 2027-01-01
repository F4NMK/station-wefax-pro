@echo off
rem ============================================================================================
rem  Station WEFAX PRO - compilation en .exe Windows (PyInstaller)
rem
rem  Double-cliquer ce fichier dans le dossier du programme (la ou se trouve station_wefax_pro_qt.py).
rem  Resultat : dist\station_wefax_pro_X.Y.Z\StationWEFAXPro.exe  (+ son dossier _internal)
rem             dist\station_wefax_pro_X.Y.Z_windows.zip            (a distribuer, ex. equipes ADRASEC)
rem
rem  - Environnement de compilation isole (.venv_compilation) : seules les dependances du programme
rem    (requirements.txt + requirements-qt.txt) et PyInstaller y sont installees ; le Python du PC
rem    n'est pas modifie. Il faut Internet a la premiere compilation.
rem  - Le .exe ouvre l'interface choisie (Qt par defaut, Tkinter sinon), comme Lancer_Station_WEFAX_PRO.bat.
rem  - Donnees : un dossier StationWEFAXPro commun est cree a cote des dossiers de version
rem    (dist\StationWEFAXPro) ; les versions suivantes, posees au meme endroit, le reprennent.
rem  - Rien n'est emis, aucun reglage radio n'est touche : ce script ne fait que construire le programme.
rem
rem  Python : portable (WinPython, dans un dossier voisin) ou installe ; voir outils\chercher_python.bat.
rem
rem  Options : --sans-zip   ne fabrique pas l'archive .zip
rem            --propre     recree l'environnement de compilation depuis zero
rem ============================================================================================
setlocal EnableExtensions
cd /d "%~dp0"
rem Reglages laisses par d'autres logiciels Python : ils ne doivent pas entrer dans la compilation.
set "PYTHONHOME="
set "PYTHONPATH="
set "PIP_USER="
set "PYTHONUTF8=1"
title Compilation Station WEFAX PRO
set "SRC=%~dp0"
set "MAKEZIP=1"
set "CLEANVENV=0"
for %%A in (%*) do (
  if /i "%%~A"=="--sans-zip" set "MAKEZIP=0"
  if /i "%%~A"=="--propre" set "CLEANVENV=1"
)

if not exist "%SRC%station_wefax_pro_qt.py" (
  echo [ERREUR] station_wefax_pro_qt.py introuvable : placez ce fichier dans le dossier du programme.
  goto :echec
)

echo.
echo === 1/6  Recherche de Python 3.12 ou plus recent ===
call "%SRC%outils\chercher_python.bat"
if not defined PYCMD (
  echo Aucun Python trouve, ni installe dans Windows, ni portable dans les dossiers voisins.
  echo S'il est ailleurs, glissez son fichier python.exe dans cette fenetre, puis appuyez sur Entree.
  set /p "STATION_WEFAX_PYTHON=python.exe : "
)
if not defined PYCMD if defined STATION_WEFAX_PYTHON set "STATION_WEFAX_PYTHON=%STATION_WEFAX_PYTHON:"=%"
if not defined PYCMD if defined STATION_WEFAX_PYTHON call "%SRC%outils\chercher_python.bat"
if not defined PYCMD (
  echo [ERREUR] Python 3.12 ou plus recent, 64 bits, introuvable. Un Python portable ^(WinPython^) ou celui de python.org convient.
  goto :echec
)
echo Python retenu : %PYCMD%
rem Conda range ses bibliotheques systeme a part : sans elles le .exe se ferme aussitot lance.
set "PYDIR="
for %%P in (%PYCMD%) do if exist "%%~dpPLibrary\bin" set "PYDIR=%%~dpP"
if "%PYCMD:"=%"=="python" for %%P in (python.exe) do set "PYDIR=%%~dp$PATH:P"
if defined PYDIR if exist "%PYDIR%Library\bin" set "PATH=%PYDIR%;%PYDIR%Library\bin;%PATH%"

set "VER="
set "VERFILE=%TEMP%\station_wefax_version.txt"
%PYCMD% -c "import sys; sys.path.insert(0, '.'); from wefax_station.version import SOFTWARE_VERSION as v; print(v)" > "%VERFILE%"
if not errorlevel 1 set /p VER=<"%VERFILE%"
del "%VERFILE%" >nul 2>nul
if not defined VER (
  echo [ERREUR] Version du programme illisible ^(wefax_station\version.py^).
  goto :echec
)
echo Version a compiler : %VER%

echo.
echo === 2/6  Environnement de compilation isole (.venv_compilation) ===
set "VENV=%SRC%.venv_compilation"
set "VPY=%VENV%\Scripts\python.exe"
rem Environnement d'une compilation precedente dont le Python a ete deplace, remplace ou supprime : refait.
if exist "%VPY%" "%VPY%" -c "import pip, tkinter" >nul 2>nul || set "CLEANVENV=1"
if "%CLEANVENV%"=="1" if exist "%VENV%" rmdir /s /q "%VENV%"
if not exist "%VPY%" (
  %PYCMD% -m venv "%VENV%"
  if errorlevel 1 (
    echo [ERREUR] Creation de l'environnement impossible.
    goto :echec
  )
)

echo.
echo === 3/6  Installation des dependances et de PyInstaller ===
"%VPY%" -m pip install --disable-pip-version-check --upgrade pip >nul
"%VPY%" -m pip install --disable-pip-version-check -r "%SRC%requirements.txt" -r "%SRC%requirements-qt.txt" "pyinstaller>=6.3"
if errorlevel 1 (
  echo [ERREUR] Installation des dependances echouee. Causes habituelles : pas d'Internet, disque plein,
  echo          ou dossier du programme trop profond : essayez depuis un chemin court, par exemple C:\wefax
  goto :echec
)
"%VPY%" -c "import numpy, scipy, cv2, PIL, serial, serial.tools.list_ports, sounddevice, PySide6, tkinter; print('Dependances OK')"
if errorlevel 1 (
  echo [ERREUR] Une dependance ne se charge pas ^(voir le message ci-dessus^).
  goto :echec
)

echo.
echo === 4/6  Compilation (plusieurs minutes) ===
set "WORK=%SRC%compilation"
if exist "%WORK%" rmdir /s /q "%WORK%"
"%VPY%" -m PyInstaller --noconfirm --clean --onedir --windowed ^
  --name StationWEFAXPro ^
  --distpath "%WORK%\dist" --workpath "%WORK%\build" --specpath "%WORK%" ^
  --paths "%SRC%." ^
  --collect-submodules wefax_station ^
  --hidden-import serial.tools.list_ports_windows ^
  --add-data "%SRC%docs\Guide_Station_WEFAX_PRO.html;docs" ^
  --add-data "%SRC%LICENSE;." ^
  --add-data "%SRC%wefax_station\assets;wefax_station\assets" ^
  --exclude-module matplotlib --exclude-module IPython --exclude-module pytest ^
  "%SRC%station_wefax_pro_qt.py"
if errorlevel 1 (
  echo [ERREUR] PyInstaller a echoue : voir les messages ci-dessus.
  goto :echec
)
if not exist "%WORK%\dist\StationWEFAXPro\StationWEFAXPro.exe" (
  echo [ERREUR] StationWEFAXPro.exe n'a pas ete produit.
  goto :echec
)

echo.
echo === 5/6  Rangement dans dist\station_wefax_pro_%VER% ===
set "OUT=%SRC%dist"
set "TARGET=%OUT%\station_wefax_pro_%VER%"
if not exist "%OUT%" mkdir "%OUT%"
if exist "%TARGET%" (
  echo Le dossier "%TARGET%" existe deja ^(meme version^).
  choice /c ON /m "Le remplacer par cette compilation (vos donnees, dans dist\StationWEFAXPro, ne sont pas touchees)"
  if errorlevel 2 (
    echo Compilation laissee dans "%WORK%\dist\StationWEFAXPro" ; dossier existant conserve.
    set "TARGET=%WORK%\dist\StationWEFAXPro"
    goto :fin
  )
  rmdir /s /q "%TARGET%"
)
move "%WORK%\dist\StationWEFAXPro" "%TARGET%" >nul
if errorlevel 1 (
  echo [ERREUR] Deplacement impossible : le programme compile est-il ouvert ?
  goto :echec
)
rmdir /s /q "%WORK%" 2>nul

if "%MAKEZIP%"=="1" (
  echo.
  echo === 6/6  Archive a distribuer ===
  "%VPY%" -c "import shutil, sys; shutil.make_archive(sys.argv[1], 'zip', sys.argv[2], sys.argv[3])" "%OUT%\station_wefax_pro_%VER%_windows" "%OUT%" "station_wefax_pro_%VER%"
  if errorlevel 1 (
    echo [ATTENTION] Archive .zip non creee ; le dossier compile est utilisable tel quel.
  ) else (
    echo Archive : "%OUT%\station_wefax_pro_%VER%_windows.zip"
  )
) else (
  echo.
  echo === 6/6  Archive .zip non demandee ^(--sans-zip^) ===
)

rem Partage des donnees avec la version Python de ce dossier : seulement sur demande, et APRES le .zip
rem (le .zip distribue reste neutre : chaque operateur a ses propres donnees a cote du programme).
if exist "%SRC%StationWEFAXPro\configuration" (
  echo.
  echo Ce dossier contient deja des donnees de la version Python : "%SRC%StationWEFAXPro"
  choice /c ON /m "Le .exe doit-il utiliser ces memes donnees (reglages, profil, archives) - ne pas lancer les deux en meme temps"
  if not errorlevel 2 (
    "%VPY%" -c "import pathlib, sys; pathlib.Path(sys.argv[1]).write_text(sys.argv[2], encoding='utf-8')" "%TARGET%\portable_root_path.txt" "%SRC%StationWEFAXPro"
    echo Donnees partagees : "%SRC%StationWEFAXPro"
  ) else (
    echo Donnees du .exe : "%OUT%\StationWEFAXPro" ^(creees au premier lancement^)
  )
)

:fin
echo.
echo ============================================================================================
echo  Termine. Programme : "%TARGET%\StationWEFAXPro.exe"
echo  Pour distribuer : envoyer le .zip ; l'operateur le decompresse ou il veut et lance StationWEFAXPro.exe.
echo  Mise a jour : decompresser la nouvelle version a cote de l'ancienne, les donnees communes sont reprises.
echo ============================================================================================
pause
exit /b 0

:echec
echo.
echo Compilation interrompue.
pause
exit /b 1
