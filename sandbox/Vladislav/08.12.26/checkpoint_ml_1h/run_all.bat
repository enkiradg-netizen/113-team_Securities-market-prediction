@echo off
rem Двойной клик — вся работа папки checkpoint_ml_1h: спросит имя и пароль от диска.
chcp 65001 >nul
cd /d "%~dp0"
python run_all.py
pause
