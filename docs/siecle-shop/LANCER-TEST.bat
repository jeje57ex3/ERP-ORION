@echo off
cd /d "%~dp0"
echo Demarrage du site SIÈCLE en mode test...
where py >nul 2>nul
if %errorlevel%==0 (
  start "" /B py -m http.server 8000
) else (
  start "" /B python -m http.server 8000
)
timeout /t 2 /nobreak >nul
start "" http://127.0.0.1:8000
echo.
echo Le site tourne sur http://127.0.0.1:8000
echo Fermez cette fenetre pour arreter le serveur.
pause >nul
