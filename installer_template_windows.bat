@echo off
setlocal
chcp 65001 >nul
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

set "MKS_SRC=%~f0"
set "MKS_DEST=%TARGET%\mks_printer.py"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$l=[IO.File]::ReadAllLines($env:MKS_SRC,[Text.Encoding]::UTF8); $i=[Array]::LastIndexOf($l,'@@MKS_PLUGIN_START@@'); if($i -lt 0){exit 2}; $t=($l[($i+1)..($l.Length-1)] -join [char]10)+[char]10; if(-not $t.StartsWith('# /// script') -or $t.Length -lt 1000){exit 3}; [IO.File]::WriteAllText($env:MKS_DEST,$t,(New-Object Text.UTF8Encoding($false)))"
if errorlevel 1 (
  echo Не удалось извлечь плагин из установщика.
  echo Запускайте готовый файл "Установить MKS Printer.bat" из релиза или папки plugin, а не шаблон из корня проекта.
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
