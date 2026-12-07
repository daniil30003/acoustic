@echo off
rem Сборка переносимой папки приложения под Windows.
rem Запускать из корня репозитория.

python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install pyinstaller
python -m PyInstaller packaging\acustic.spec --noconfirm

echo.
echo Готово: dist\acustic\acustic.exe
echo Папку dist\acustic можно копировать на целевую машину без Python.
pause
