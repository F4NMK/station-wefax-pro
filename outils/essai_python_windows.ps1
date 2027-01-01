# Essai sur Windows de outils\chercher_python.bat et du lanceur, dans des configurations différentes (2.54.1).
# Lancé par .github/workflows/compilation_windows.yml ; demande des Python déjà présents (hostedtoolcache).
$ErrorActionPreference = "Stop"
$src = (Get-Location).Path
$cache = "C:\hostedtoolcache\windows\Python"
function Version($v) { (Get-ChildItem $cache -Directory -Filter "$v.*" | Where-Object { Test-Path "$($_.FullName)\x64\python.exe" } | Select-Object -Last 1).FullName + "\x64" }
$p11 = Version "3.11"; $p12 = Version "3.12"; $p13 = Version "3.13"; $p14 = Version "3.14"
"3.11 : $p11 | 3.12 : $p12 | 3.13 : $p13 | 3.14 : $p14 | Conda : $env:CONDA"
$embed = "$env:RUNNER_TEMP\embed"
Invoke-WebRequest "https://www.python.org/ftp/python/3.13.5/python-3.13.5-embed-amd64.zip" -OutFile "$embed.zip"
Expand-Archive "$embed.zip" $embed
$sys = "C:\Windows\System32"
$fautes = 0
$n = 0
function Essai($nom, $dossier, $lien, $cible, $chemin, $variables, $mode, $attendu) {
  # $lien : emplacement (relatif au dossier parent, ou absolu) où l'opérateur a rangé son Python ; $chemin : son PATH
  $script:n++
  $base = "C:\essai$($script:n)"
  $prog = "$base\$dossier\station-wefax-pro"
  New-Item -ItemType Directory -Force "$prog\outils", "$base\local", "$base\profil" | Out-Null
  Copy-Item "$src\*.bat", "$src\requirements*.txt" $prog; Copy-Item "$src\outils\*.bat" "$prog\outils"
  if ($lien) {
    $l = $lien.Replace("{local}", "$base\local").Replace("{profil}", "$base\profil").Replace("{base}", "$base\$dossier")
    New-Item -ItemType Directory -Force (Split-Path $l) | Out-Null
    New-Item -ItemType Junction -Path $l -Target $cible | Out-Null
  }
  if ($mode -eq "GLISSER") { New-Item "$prog\station_wefax_pro_qt.py" | Out-Null; Set-Content "$base\saisie.txt" "`"$p13\python.exe`"" }
  $psi = New-Object System.Diagnostics.ProcessStartInfo "$sys\cmd.exe"
  if ($mode -eq "LANCEUR") { $psi.Arguments = "/s /c `"`"$prog\Lancer_Station_WEFAX_PRO.bat`" < NUL`"" }
  elseif ($mode -eq "GLISSER") { $psi.Arguments = "/s /c `"`"$prog\Compiler_Station_WEFAX_PRO_exe.bat`" < `"$base\saisie.txt`"`"" }
  else { $psi.Arguments = "/s /c `"call `"$prog\outils\chercher_python.bat`" $mode & set PYCMD`"" }
  $psi.UseShellExecute = $false; $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true
  $psi.WorkingDirectory = $prog
  $psi.Environment["PATH"] = "$sys;$chemin"; $psi.Environment["LOCALAPPDATA"] = "$base\local"; $psi.Environment["USERPROFILE"] = "$base\profil"
  $psi.Environment["ProgramFiles"] = "$base\programmes"; $psi.Environment["ProgramData"] = "$base\donnees"
  foreach ($k in $variables.Keys) { $psi.Environment[$k] = $variables[$k] }
  $p = [System.Diagnostics.Process]::Start($psi)
  $err = $p.StandardError.ReadToEndAsync(); $out = $p.StandardOutput.ReadToEnd().Trim(); $p.WaitForExit()
  $ok = $out -match $attendu
  if (-not $ok) { $script:fautes++ }
  "$(if ($ok) { 'OK    ' } else { 'FAUTE ' }) $nom  ->  $out"
  if (-not $ok) { "       attendu : $attendu   erreurs : $($err.Result)" }
}
$vide = '^$'
Essai "aucun Python" "simple" $null $null "" @{} "" $vide
Essai "Python 3.12 dans le PATH" "simple" $null $null $p12 @{} "" '^PYCMD=python$'
Essai "Python 3.14 dans le PATH" "simple" $null $null $p14 @{} "" '^PYCMD=python$'
Essai "Python 3.11 seulement : trop ancien" "simple" $null $null $p11 @{} "" $vide
Essai "3.11 dans le PATH et 3.13 portable voisin" "simple" "{base}\WinPython\python" $p13 $p11 @{} "" 'WinPython\\python\\python\.exe"$'
Essai "WinPython tel que décompressé (WPy64-...)" "simple" "{base}\WPy64-31350\python" $p13 "" @{} "" 'WPy64-31350\\python\\python\.exe"$'
Essai "ancien WinPython (python-3.12.x.amd64)" "simple" "{base}\WPy64-31230\python-3.12.3.amd64" $p12 "" @{} "" 'amd64\\python\.exe"$'
Essai "dossier avec accent, parenthèses et &" "Équipe (06) & l'été" "{base}\WinPython\python" $p13 "" @{} "" 'WinPython\\python\\python\.exe"$'
Essai "installé pour l'utilisateur, ni PATH ni lanceur" "simple" "{local}\Programs\Python\Python313" $p13 "" @{} "" 'Python313\\python\.exe"$'
Essai "Miniconda, hors du PATH" "simple" "{profil}\miniconda3" $env:CONDA "" @{} "" 'miniconda3\\python\.exe"$'
Essai "Python désigné par l'opérateur" "simple" $null $null "" @{ STATION_WEFAX_PYTHON = "$p13\python.exe" } "" '3\.13.*python\.exe"$'
Essai "Python désigné mais absent : la suite est cherchée" "simple" $null $null $p12 @{ STATION_WEFAX_PYTHON = "C:\rien\python.exe" } "" '^PYCMD=python$'
Essai "Python embarqué, incomplet, puis 3.12 du PATH" "simple" "{base}\python" $embed $p12 @{} "" '^PYCMD=python$'
Essai "lancer : Python sans les bibliothèques" "simple" $null $null $p13 @{} "lancer" $vide
Essai "lanceur : bibliothèques manquantes, commande donnée" "Équipe (06) & l'été" $null $null $p13 @{} "LANCEUR" 'python -m pip install -r requirements'
Essai "lanceur : aucun Python, explication" "simple" $null $null "" @{} "LANCEUR" 'Aucun Python 3\.12'
Essai "compilation : python.exe glissé dans la fenêtre" "Équipe (06) & l'été" $null $null "" @{} "GLISSER" 'Python retenu : "C:.*3\.13.*python\.exe"'
"py de ce PC : "; & cmd /c "py -0p" 2>&1
if ($fautes) { throw "$fautes configuration(s) en faute" }
"Toutes les configurations sont bonnes."
