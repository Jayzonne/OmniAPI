@echo off
chcp 65001 >nul
title OmniAPI
cd /d "%~dp0"

rem --- Trouver Python ---
set PY=
where py >nul 2>nul && set PY=py -3
if not defined PY (where python >nul 2>nul && set PY=python)
if not defined PY (
  echo.
  echo  Python n'est pas installe sur ce PC.
  echo  La page de telechargement va s'ouvrir : installe Python 3, en cochant bien
  echo  la case "Add python.exe to PATH" en bas de la premiere fenetre.
  echo  Puis relance ce fichier.
  echo.
  start https://www.python.org/downloads/
  pause
  exit /b
)

rem --- Premiere installation (une seule fois, environ 1 minute) ---
if not exist ".venv\installe.ok" (
  echo.
  echo  Premiere installation d'OmniAPI, patiente une minute...
  %PY% -m venv .venv || (echo Echec de creation de l'environnement Python & pause & exit /b)
  ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || (echo Echec de l'installation & pause & exit /b)
  echo ok> ".venv\installe.ok"
)

echo.
echo  Demarrage d'OmniAPI... le tableau de bord va s'ouvrir dans ton navigateur.
echo  Si Windows demande l'autorisation du pare-feu, accepte "reseaux prives"
echo  (necessaire pour que ton telephone puisse envoyer ses donnees).
echo.
".venv\Scripts\python.exe" -m omniapi --open
pause
