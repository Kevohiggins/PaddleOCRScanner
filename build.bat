@echo off
echo === Starting Compilation with PyInstaller... ===
if exist dist rd /s /q dist
.venv\Scripts\python -m PyInstaller "PaddleOCR Scanner.spec" --distpath dist --noconfirm

echo === Copying manual.html to the compiled root folder ===
copy "manual.html" "dist\PaddleOCRScanner\"

echo === Done! Check the dist folder. ===