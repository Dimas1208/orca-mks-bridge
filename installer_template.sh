#!/bin/bash
# Установщик плагина «MKS Printer» для OrcaSlicer (macOS). Плагин вшит в этот файл.
# ORCA_DATA_DIR можно задать, чтобы поставить плагин в другое место (тогда проверка запущенной Orca пропускается).
set -e
clear 2>/dev/null || true
echo "Установка плагина MKS Printer для OrcaSlicer"
echo

DATA="${ORCA_DATA_DIR:-$HOME/Library/Application Support/OrcaSlicer}"
if [ -z "$ORCA_DATA_DIR" ] && pgrep -x OrcaSlicer >/dev/null 2>&1; then
  echo "OrcaSlicer сейчас запущена. Закройте её (Cmd+Q) и запустите установщик снова."
  read -n 1 -s -r -p "Нажмите любую клавишу..."; echo
  exit 1
fi
if [ -z "$ORCA_DATA_DIR" ] && [ ! -d "$DATA" ]; then
  echo "Папка данных OrcaSlicer не найдена: $DATA"
  echo "Запустите OrcaSlicer один раз, закройте её и повторите установку."
  read -n 1 -s -r -p "Нажмите любую клавишу..."; echo
  exit 1
fi

TARGET="$DATA/orca_plugins/mks_printer"
mkdir -p "$TARGET"
cat > "$TARGET/mks_printer.py" <<'MKS_PLUGIN_EOF_7f3a'
@PLUGIN@
MKS_PLUGIN_EOF_7f3a

echo "Готово: $TARGET/mks_printer.py"
echo
echo "Дальше: запустите OrcaSlicer, включите плагин «MKS Printer» в окне Plugins,"
echo "подтвердите запрос прав и введите IP принтера на вкладке «MKS Printer»."
read -n 1 -s -r -p "Нажмите любую клавишу..."; echo
