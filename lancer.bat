@echo off
cd /d "%~dp0"
where py >nul 2>nul && (py jobradar.py page) || (python jobradar.py page)
pause
