#!/bin/bash
# Двойной клик — вся работа папки checkpoint_ml_1h: спросит имя и пароль от диска.
cd "$(dirname "$0")"
python3 run_all.py
echo
read -n 1 -s -r -p "Готово. Нажмите любую клавишу, чтобы закрыть окно."
