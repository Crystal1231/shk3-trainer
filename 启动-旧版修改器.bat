@echo off
cd /d "%~dp0"
where pythonw >nul 2>nul
if %errorlevel%==0 (
    start "" pythonw "%~dp0shk3_trainer.py"
) else (
    start "" python "%~dp0shk3_trainer.py"
)
