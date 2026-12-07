#!/bin/sh
# Сборка переносимой папки приложения под Linux / Astra.
# Запускать из корня репозитория.
set -e

python3 -m pip install --upgrade pip
python3 -m pip install -r requirements.txt
python3 -m pip install pyinstaller
python3 -m PyInstaller packaging/acustic.spec --noconfirm

echo
echo "Готово: dist/acustic/acustic"
echo "Папку dist/acustic можно переносить на машину с теми же библиотеками Qt/GL."
