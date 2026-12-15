@echo off
setlocal
rem Установщик плагина «MKS Printer» для OrcaSlicer (Windows). Плагин вшит в этот файл.
rem ORCA_DATA_DIR можно задать, чтобы поставить плагин в другое место (тогда проверка запущенной Orca пропускается).
title Установка плагина MKS Printer для OrcaSlicer
echo Установка плагина MKS Printer для OrcaSlicer
echo.

set "DATA=%APPDATA%\OrcaSlicer"
if not "%ORCA_DATA_DIR%"=="" set "DATA=%ORCA_DATA_DIR%"

if "%ORCA_DATA_DIR%"=="" (
  tasklist /FI "IMAGENAME eq orca-slicer.exe" 2>NUL | find /I "orca-slicer.exe" >NUL
  if not errorlevel 1 (
    echo OrcaSlicer сейчас запущена. Закройте её и запустите установщик снова.
    pause
    exit /b 1
  )
)

if "%ORCA_DATA_DIR%"=="" if not exist "%DATA%" (
  echo Папка данных OrcaSlicer не найдена: %DATA%
  echo Запустите OrcaSlicer один раз, закройте её и повторите установку.
  pause
  exit /b 1
)

set "TARGET=%DATA%\orca_plugins\mks_printer"
if not exist "%TARGET%" mkdir "%TARGET%"

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$lines = Get-Content -LiteralPath '%~f0' -Encoding UTF8;" ^
  "$start = ($lines | Select-String -Pattern '^@@MKS_PLUGIN_START@@$').LineNumber;" ^
  "Set-Content -LiteralPath '%TARGET%\mks_printer.py' -Value $lines[$start..($lines.Length-1)] -Encoding UTF8"
if errorlevel 1 (
  echo Не удалось записать плагин.
  pause
  exit /b 1
)

echo Готово: %TARGET%\mks_printer.py
echo.
echo Дальше: запустите OrcaSlicer, включите плагин «MKS Printer» в окне Plugins,
echo подтвердите запрос прав и введите IP принтера на вкладке «MKS Printer».
pause
exit /b 0

@@MKS_PLUGIN_START@@
@PLUGIN@
