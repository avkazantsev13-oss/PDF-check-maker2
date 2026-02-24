#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Скрипт генерации PDF-чеков из данных (CSV/JSON) и HTML-шаблонов.
Поддержка кириллицы через DejaVu Sans. Работает на Windows и macOS.
"""

import csv
import json
import os
import platform
import re
import subprocess
import sys
from pathlib import Path

# Опциональные зависимости
try:
    import pandas as pd
    HAS_PANDAS = True
except ImportError:
    HAS_PANDAS = False

try:
    from weasyprint import HTML
    HAS_WEASYPRINT = True
except ImportError:
    HAS_WEASYPRINT = False


# Директории относительно корня проекта
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
TEMPLATES_DIR = BASE_DIR / "templates"
OUTPUT_DIR = BASE_DIR / "output"

# Ключ для идентификации чеков (invoice id)
INVOICE_ID_KEY = "invoice_id"


def ensure_dirs():
    """Создаёт директории data, templates, output при отсутствии."""
    for d in (DATA_DIR, TEMPLATES_DIR, OUTPUT_DIR):
        d.mkdir(parents=True, exist_ok=True)


def get_data_files():
    """Возвращает списки путей к CSV и JSON в /data."""
    if not DATA_DIR.exists():
        return [], []
    csv_files = sorted(DATA_DIR.glob("*.csv"))
    json_files = sorted(DATA_DIR.glob("*.json"))
    return csv_files, json_files


def get_template_files():
    """Возвращает список путей к HTML-шаблонам в /templates."""
    if not TEMPLATES_DIR.exists():
        return []
    return sorted(TEMPLATES_DIR.glob("*.html"))


def load_csv(path: Path):
    """Читает CSV через pandas или csv. Возвращает list[dict]."""
    path = Path(path)
    if not path.exists():
        return []
    try:
        if HAS_PANDAS:
            df = pd.read_csv(path, encoding="utf-8")
            # нормализуем имена колонок (пробелы, регистр для ключа invoice_id)
            df.columns = [str(c).strip() for c in df.columns]
            return df.to_dict(orient="records")
        with open(path, "r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            return list(reader)
    except Exception as e:
        print(f"  Ошибка чтения CSV {path.name}: {e}")
        return []


def load_json(path: Path):
    """Читает JSON стандартной библиотекой. Ожидает список или объект с ключом списка."""
    path = Path(path)
    if not path.exists():
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            # ищем первый ключ, ведущий на список (invoices, items, data и т.д.)
            for key in ("invoices", "items", "data", "records"):
                if key in data and isinstance(data[key], list):
                    return data[key]
            # иначе один объект как один чек
            return [data] if data else []
        return []
    except Exception as e:
        print(f"  Ошибка чтения JSON {path.name}: {e}")
        return []


def load_data_file(path: Path):
    """Загружает данные из CSV или JSON. Возвращает list[dict]."""
    path = Path(path)
    suf = path.suffix.lower()
    if suf == ".csv":
        return load_csv(path)
    if suf == ".json":
        return load_json(path)
    return []


def get_invoice_id_key(records: list) -> str:
    """Определяет имя поля с идентификатором чека (invoice id)."""
    if not records:
        return INVOICE_ID_KEY
    first = records[0]
    if isinstance(first, dict):
        for key in (INVOICE_ID_KEY, "invoice_id", "id", "number", "invoice"):
            if key in first:
                return key
        # первый ключ
        return next(iter(first), INVOICE_ID_KEY)
    return INVOICE_ID_KEY


def get_invoice_ids(records: list) -> list:
    """Возвращает список уникальных invoice id из записей."""
    key = get_invoice_id_key(records)
    seen = set()
    result = []
    for r in records:
        if not isinstance(r, dict):
            continue
        val = r.get(key)
        if val is not None and val not in seen:
            seen.add(val)
            result.append(val)
    return result


def read_template(path: Path) -> str:
    """Читает HTML-шаблон из файла."""
    path = Path(path)
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def substitute_template(html: str, context: dict) -> str:
    """Подставляет в HTML плейсхолдеры {{ key }} из context."""
    for key, value in context.items():
        placeholder = "{{ " + str(key) + " }}"
        html = html.replace(placeholder, str(value) if value is not None else "")
    # убираем оставшиеся плейсхолдеры
    html = re.sub(r"\s*\{\{\s*\w+\s*\}\}\s*", " ", html)
    return html


def inject_cyrillic_css(html: str) -> str:
    """Добавляет стиль с шрифтом DejaVu Sans для кириллицы (если ещё нет)."""
    if "DejaVu" in html or "font-family" in html:
        return html
    style = """
    <style>
      body, .invoice { font-family: 'DejaVu Sans', 'Liberation Sans', Arial, sans-serif; }
    </style>
    """
    if "</head>" in html:
        return html.replace("</head>", style + "\n</head>")
    return style + "\n" + html


def render_pdf(html_content: str, output_path: Path) -> bool:
    """Генерирует PDF из HTML через WeasyPrint. Возвращает True при успехе."""
    if not HAS_WEASYPRINT:
        print("  Установите WeasyPrint: pip install weasyprint")
        return False
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        html_content = inject_cyrillic_css(html_content)
        doc = HTML(string=html_content, base_url=str(BASE_DIR))
        doc.write_pdf(str(output_path))
        return True
    except Exception as e:
        print(f"  Ошибка WeasyPrint: {e}")
        return False


def open_pdf(path: Path):
    """Открывает PDF в системной программе (Windows / macOS)."""
    path = Path(path).resolve()
    if not path.exists():
        return
    system = platform.system()
    try:
        if system == "Windows":
            os.startfile(str(path))
        elif system == "Darwin":
            subprocess.run(["open", str(path)], check=False)
        else:
            subprocess.run(["xdg-open", str(path)], check=False)
    except Exception as e:
        print(f"  Не удалось открыть PDF: {e}")


def choice_index(prompt: str, options: list, allow_zero_exit: bool = False) -> int:
    """Запрашивает у пользователя номер варианта (1..n). Возвращает индекс 0..n-1 или -1 для выхода."""
    if not options:
        return -1
    while True:
        raw = input(prompt).strip()
        if allow_zero_exit and raw == "0":
            return -1
        try:
            n = int(raw)
            if 1 <= n <= len(options):
                return n - 1
        except ValueError:
            pass
        print("  Введите номер из списка (или 0 для выхода).")


def main():
    ensure_dirs()

    if not HAS_WEASYPRINT:
        print("Установите WeasyPrint: pip install weasyprint")
        sys.exit(1)

    csv_files, json_files = get_data_files()
    data_files = csv_files + json_files
    templates = get_template_files()

    print()
    print("  === Файлы с данными (CSV / JSON) ===")
    if not data_files:
        print("  (в директории data нет CSV и JSON)")
    else:
        for i, f in enumerate(data_files, 1):
            print(f"    {i}. {f.name}")

    print()
    print("  === HTML-шаблоны ===")
    if not templates:
        print("  (в директории templates нет .html)")
    else:
        for i, f in enumerate(templates, 1):
            print(f"    {i}. {f.name}")

    if not data_files:
        print("\n  Добавьте CSV или JSON в папку data и запустите снова.")
        return
    if not templates:
        print("\n  Добавьте HTML-шаблоны в папку templates и запустите снова.")
        return

    # Выбор файла данных
    data_idx = choice_index("\n  Выберите файл данных (номер): ", data_files, allow_zero_exit=True)
    if data_idx < 0:
        print("  Выход.")
        return
    data_path = data_files[data_idx]
    records = load_data_file(data_path)
    if not records:
        print("  В выбранном файле нет записей.")
        return

    # Выбор шаблона
    tpl_idx = choice_index("  Выберите HTML-шаблон (номер): ", templates, allow_zero_exit=True)
    if tpl_idx < 0:
        print("  Выход.")
        return
    template_path = templates[tpl_idx]
    template_html = read_template(template_path)

    # Список чеков по invoice id
    id_key = get_invoice_id_key(records)
    invoice_ids = get_invoice_ids(records)
    print()
    print("  === Доступные чеки (invoice id) ===")
    for i, inv_id in enumerate(invoice_ids, 1):
        print(f"    {i}. {inv_id}")

    inv_idx = choice_index("\n  Выберите invoice id (номер): ", invoice_ids, allow_zero_exit=True)
    if inv_idx < 0:
        print("  Выход.")
        return
    chosen_id = invoice_ids[inv_idx]

    # Находим запись для выбранного id
    record = None
    for r in records:
        if isinstance(r, dict) and r.get(id_key) == chosen_id:
            record = r
            break
    if not record:
        print("  Запись не найдена.")
        return

    # Подстановка в шаблон и генерация PDF
    filled_html = substitute_template(template_html, record)
    safe_id = re.sub(r'[^\w\-]', '_', str(chosen_id))
    out_name = f"invoice_{safe_id}.pdf"
    out_path = OUTPUT_DIR / out_name

    print(f"\n  Генерация PDF: {out_name}")
    if render_pdf(filled_html, out_path):
        print(f"  Сохранено: {out_path}")
        open_pdf(out_path)
    else:
        print("  Не удалось сгенерировать PDF.")


if __name__ == "__main__":
    main()
