@echo off
setlocal
cd /d "%~dp0\.."

echo === XrayShield VPN - Windows (.exe) Derleme ===
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

pyinstaller --noconfirm --clean --onefile --windowed ^
    --name "XrayShield-VPN" ^
    --hidden-import "PyQt6.QtCore" ^
    --hidden-import "PyQt6.QtGui" ^
    --hidden-import "PyQt6.QtWidgets" ^
    main.py

echo.
echo Derleme tamamlandi! Cikti dosyasi: dist\XrayShield-VPN.exe
pause
