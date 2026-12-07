@echo off
python run_all.py %*
if %errorlevel% neq 0 exit /b %errorlevel%
start reports\dashboard.html
