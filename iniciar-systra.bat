@echo off
chcp 65001 >nul
title SyStra ERP - Demo
cd /d "%~dp0backend"
set PY=
where py >nul 2>nul && set PY=py -3
if "%PY%"=="" ( where python >nul 2>nul && set PY=python )
if "%PY%"=="" (
  echo No se encontro Python. Instale Python 3.11 o superior desde https://www.python.org/downloads/
  echo Marque la casilla "Add python.exe to PATH" durante la instalacion y vuelva a abrir este archivo.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo Preparando SyStra ERP por primera vez. Esto tarda 1 a 3 minutos...
  %PY% -m venv .venv || ( echo No se pudo crear el entorno de Python. & pause & exit /b 1 )
  ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || ( echo Fallo la instalacion de dependencias. Revise su conexion a internet. & pause & exit /b 1 )
)
echo.
echo  SyStra ERP se esta iniciando. La primera vez genera la empresa demo (unos 20 segundos).
echo  Se abrira el navegador en http://localhost:8000
echo  Usuario: admin@systra.local   Contrasena: Admin123*
echo  Para detener el sistema cierre esta ventana.
echo.
start "" cmd /c "timeout /t 25 >nul & start http://localhost:8000"
".venv\Scripts\python.exe" -m uvicorn app.main:app --port 8000
pause
