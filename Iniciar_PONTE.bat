@echo off
setlocal EnableExtensions
title PONTE - Iniciar aplicativo
cd /d "%~dp0" || goto FALHA

if not exist "interface.py" goto FALHA
if not exist "requirements.txt" goto FALHA
if not exist "requirements-interface.txt" goto FALHA

set "PYTHON_VENV=%CD%\.venv\Scripts\python.exe"

if exist "%PYTHON_VENV%" goto CHECAR

echo [1/3] Criando ambiente virtual...
py -3.10 -c "import sys" >nul 2>&1
if not errorlevel 1 (
    py -3.10 -m venv ".venv"
) else (
    py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
    if not errorlevel 1 (
        py -3 -m venv ".venv"
    ) else (
        python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
        if errorlevel 1 goto FALHA
        python -m venv ".venv"
    )
)

if not exist "%PYTHON_VENV%" goto FALHA

:CHECAR
echo [2/3] Conferindo bibliotecas...

"%PYTHON_VENV%" -c "import cv2, cv2_enumerate_cameras, dotenv, pyttsx3; from google import genai; from PySide6 import QtWidgets, QtTextToSpeech" >nul 2>&1

if not errorlevel 1 goto INICIAR

echo Instalando dependencias do PONTE...
"%PYTHON_VENV%" -m pip install -r "requirements.txt"

if errorlevel 1 goto FALHA

"%PYTHON_VENV%" -c "import cv2, cv2_enumerate_cameras, dotenv, pyttsx3; from google import genai; from PySide6 import QtWidgets, QtTextToSpeech"

if errorlevel 1 goto FALHA

:INICIAR
echo [3/3] Abrindo PONTE...
"%PYTHON_VENV%" "interface.py"

if errorlevel 1 goto FALHA
exit /b 0

:FALHA
echo.
echo ERRO: Nao foi possivel iniciar o PONTE. Confira as mensagens acima.
pause
exit /b 1