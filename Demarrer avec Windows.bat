@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\installe.ok" (
  echo Lance d'abord "Lancer OmniAPI.bat" une fois pour l'installer.
  pause
  exit /b
)
set STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup
set VBS=%STARTUP%\OmniAPI.vbs
> "%VBS%" echo Set s = CreateObject("WScript.Shell")
>> "%VBS%" echo s.CurrentDirectory = "%~dp0"
>> "%VBS%" echo s.Run """%~dp0.venv\Scripts\pythonw.exe"" -m omniapi", 0, False
start "" wscript "%VBS%"
echo.
echo  C'est fait : OmniAPI demarrera tout seul, en arriere-plan, a chaque ouverture de session Windows.
echo  Il vient aussi d'etre lance. Tableau de bord : http://localhost:8765
echo  Pour annuler : "Ne plus demarrer avec Windows.bat"
echo.
pause
