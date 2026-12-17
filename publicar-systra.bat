@echo off
chcp 65001 >nul
title SyStra ERP - Enlace publico
cd /d "%~dp0backend"
set PY=
where py >nul 2>nul && set PY=py -3
if "%PY%"=="" ( where python >nul 2>nul && set PY=python )
if "%PY%"=="" (
  echo No se encontro Python. Instale Python 3.11 o superior desde https://www.python.org/downloads/
  echo Marque la casilla "Add python.exe to PATH" y vuelva a abrir este archivo.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo Preparando SyStra ERP por primera vez. Esto tarda 1 a 3 minutos...
  %PY% -m venv .venv || ( echo No se pudo crear el entorno de Python. & pause & exit /b 1 )
  ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || ( echo Fallo la instalacion. Revise su conexion a internet. & pause & exit /b 1 )
)
if not exist "tools\cloudflared.exe" (
  echo Descargando el tunel de Cloudflare...
  curl.exe -L -o "tools\cloudflared.exe" https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe || ( echo No se pudo descargar cloudflared. & pause & exit /b 1 )
)
if not exist "protegido.txt" (
  echo.
  echo  ANTES DE PUBLICAR: cualquiera con el enlace vera la pantalla de inicio de sesion.
  echo  Defina contrasenas nuevas: minimo 8 caracteres, con una mayuscula y un numero.
  echo  Use solo letras y numeros, sin simbolos especiales.
  echo.
  set /p ADMINPW=Nueva contrasena para admin@systra.local: 
  set /p DEMOPW=Nueva contrasena para los usuarios demo, la que usara su contador: 
  call ".venv\Scripts\python.exe" tools\proteger.py "%%ADMINPW%%" "%%DEMOPW%%" || ( pause & exit /b 1 )
  echo ok> protegido.txt
)
echo.
echo  Iniciando SyStra ERP...
start "SyStra ERP - servidor (no cerrar)" /min ".venv\Scripts\python.exe" -m uvicorn app.main:app --port 8000
timeout /t 25 >nul
echo.
echo  ===================================================================
echo   Abriendo el enlace publico. Busque abajo la linea que termina en
echo   .trycloudflare.com  y compartala con su contador.
echo   El enlace funciona mientras esta ventana y su computadora sigan encendidas.
echo   Para detener: cierre esta ventana y la ventana "SyStra ERP - servidor".
echo  ===================================================================
echo.
"tools\cloudflared.exe" tunnel --url http://localhost:8000
pause
