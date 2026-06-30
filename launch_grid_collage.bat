@echo off
setlocal
set "PYTHON_EXE=C:\Users\64474\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
set "PYTHONW_EXE=C:\Users\64474\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\pythonw.exe"
set "APP_DIR=%~dp0"
if not exist "%PYTHON_EXE%" (
  echo Bundled Codex Python was not found:
  echo %PYTHON_EXE%
  pause
  exit /b 1
)
"%PYTHON_EXE%" -c "import tkinterdnd2" >nul 2>nul
if errorlevel 1 (
  "%PYTHON_EXE%" -m pip install tkinterdnd2
  if errorlevel 1 (
    echo Failed to install tkinterdnd2. Drag-and-drop may be unavailable.
    pause
  )
)
if exist "%PYTHONW_EXE%" (
  start "" "%PYTHONW_EXE%" "%APP_DIR%grid_collage_app.py"
) else (
  start "" "%PYTHON_EXE%" "%APP_DIR%grid_collage_app.py"
)
endlocal
