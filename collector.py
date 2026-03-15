import sys
import os

# -- Решение проблемы с `ImportError: attempted relative import beyond top-level package` --
# 1. Запоминаем исходный путь
original_sys_path = list(sys.path)
# 2. Удаляем путь к скрипту из sys.path, чтобы избежать конфликта имен с локальной папкой `types`
#    и стандартной библиотекой `types`, от которой зависит `re`.
script_dir = os.path.dirname(os.path.abspath(__file__))
if script_dir in sys.path:
    sys.path.remove(script_dir)
# 3. Теперь импортируем `re` и другие стандартные библиотеки
import re
# 4. Восстанавливаем sys.path, чтобы остальные импорты в проекте работали как обычно
sys.path = original_sys_path
# ------------------------------------------------------------------------------------------


def normalize_path(path):
    return path.strip('/').replace('\\', '/').strip()


def load_blocklist(block_file):
    """Считывает BLOCKLIST из файла."""
    if not os.path.exists(block_file):
        print(f"[!] Файл {block_file} не найден, список блокировок пуст.")
        return []

    with open(block_file, 'r', encoding='utf-8') as f:
        text = f.read()

    match = re.search(r"BLOCKLIST\s*=\s*\[(.*?)\]", text, re.S)
    if not match:
        return []

    raw_list = match.group(1)
    blocklist = [normalize_path(x.strip(" '\"\n\t")) for x in raw_list.split(',') if x.strip()]
    
    return blocklist


def is_blocked_dir(root, base_path, blocklist):
    """Проверяет, заблокирован ли каталог или любой из его родительских каталогов."""
    rel_path = normalize_path(os.path.relpath(root, base_path))
    # Проверяем сам путь целиком (например, 'venv' или 'node_modules/express')
    if rel_path in blocklist:
        return True
    # Проверяем каждую часть пути (например, '__pycache__' в 'handlers/__pycache__')
    path_parts = set(rel_path.split('/'))
    for item in blocklist:
        if item in path_parts:
            return True
    return False


def is_blocked_file(full_path, base_path, blocklist):
    """Проверяет файл по относительному пути и по имени."""
    rel_path = normalize_path(os.path.relpath(full_path, base_path))
    file_name = os.path.basename(full_path)

    return rel_path in blocklist or file_name in blocklist

def clean_markdown(text):
    text = re.sub(r"`{3}.*?`{3}", "", text, flags=re.S)         # блоки кода
    text = re.sub(r"`[^`]*`", "", text)                         # inline code
    text = re.sub(r"!\[.*?\]\(.*?\)", "", text)                 # картинки
    text = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", text)       # ссылки -> просто текст
    text = re.sub(r"^#{1,6}\s*", "", text, flags=re.M)          # заголовки
    text = re.sub(r"[*_]{1,3}([^*_]+)[*_]{1,3}", r"\1", text)   # жирный/курсив
    text = re.sub(r"^>\s*", "", text, flags=re.M)               # цитаты
    text = re.sub(r"^\s*[-*+]\s+", "", text, flags=re.M)        # маркированный список
    text = re.sub(r"^\s*\d+\.\s+", "", text, flags=re.M)        # нумерованный список
    text = re.sub(r"^\s*[-*_]{3,}\s*$", "", text, flags=re.M)   # линии
    text = re.sub(r"\n{3,}", "\n\n", text)                      # лишние пустые строки
    return text.strip()

def build_project_structure(base_path, blocklist):
    structure = []
    for root, dirs, files in os.walk(base_path, topdown=True):
        # Фильтруем заблокированные директории прямо в `dirs`
        dirs[:] = [d for d in dirs if not is_blocked_dir(os.path.join(root, d), base_path, blocklist)]
        
        if is_blocked_dir(root, base_path, blocklist):
            continue

        level = root.replace(base_path, '').count(os.sep)
        indent = '│   ' * level
        folder_name = os.path.basename(root) if root != base_path else '.'

        # Не добавляем корневую папку, если она пустая
        if folder_name:
             structure.append(f"{indent}├── {folder_name}/")

        sub_indent = '│   ' * (level + 1)
        for f in sorted(files): # Сортируем для консистентности
            full_path = os.path.join(root, f)
            if not is_blocked_file(full_path, base_path, blocklist):
                structure.append(f"{sub_indent}├── {f}")

    return '\n'.join(structure)


def collect_files(base_path, blocklist):
    collected = []
    python_found = False
    md_files = []

    for root, dirs, files in os.walk(base_path, topdown=True):
        # Модифицируем dirs на лету, чтобы os.walk не заходил в них
        dirs[:] = [d for d in dirs if not is_blocked_dir(os.path.join(root, d), base_path, blocklist)]

        for f in sorted(files): # Сортируем для консистентности
            full_path = os.path.join(root, f)

            if is_blocked_file(full_path, base_path, blocklist):
                continue

            # PYTHON FILES
            if f.endswith('.py'):
                python_found = True
                rel_path = os.path.relpath(full_path, base_path)
                collected.append(f"\n\n# ==== {rel_path} ====\n")
                try:
                    with open(full_path, 'r', encoding='utf-8') as file_content:
                        collected.append(file_content.read())
                except Exception as e:
                    collected.append(f"# [Ошибка чтения {rel_path}: {e}]")

            # MD FILES
            elif f.endswith('.md'):
                md_files.append(os.path.join(root, f))

    # Если есть python-файлы → обрабатываем MD с очисткой
    if python_found:
        for full_path in md_files:
            rel_path = os.path.relpath(full_path, base_path)
            collected.append(f"\n\n# ==== {rel_path} (MD) ====\n")
            try:
                with open(full_path, 'r', encoding='utf-8') as md_content:
                    raw = md_content.read()
                    cleaned = clean_markdown(raw)
                    collected.append(cleaned)
            except Exception as e:
                collected.append(f"# [Ошибка чтения {rel_path}: {e}]")

    # Если python-файлов НЕТ → чистить MD НЕ нужно, просто добавляем как есть
    else:
        for full_path in md_files:
            rel_path = os.path.relpath(full_path, base_path)
            collected.append(f"\n\n# ==== {rel_path} ====\n")
            try:
                with open(full_path, 'r', encoding='utf-8') as md_content:
                    collected.append(md_content.read())
            except Exception as e:
                collected.append(f"# [Ошибка чтения {rel_path}: {e}]")

    return ''.join(collected), python_found

def main():
    base_path = os.path.dirname(os.path.abspath(__file__))
    block_file = os.path.join(base_path, 'block.txt')

    blocklist = load_blocklist(block_file)
    
    # Авто-блокировка самого скрипта-сборщика
    collector_name = os.path.basename(__file__)
    if collector_name not in blocklist:
        blocklist.append(collector_name)
    # И файла с результатом
    if 'ads_citi_full_code.txt' not in blocklist:
        blocklist.append('ads_citi_full_code.txt')
    if 'full_text.md' not in blocklist:
        blocklist.append('full_text.md')


    print(f"[i] Список блокировок: {blocklist}")

    structure = build_project_structure(base_path, blocklist)
    code, python_found = collect_files(base_path, blocklist)

    # Выбираем формат выходного файла
    if python_found:
        output_file = os.path.join(base_path, 'ads_citi_full_code.txt')
    else:
        output_file = os.path.join(base_path, 'full_text.md')

    with open(output_file, 'w', encoding='utf-8') as f:
        f.write("### Структура проекта ###\n")
        f.write(structure)
        f.write("\n\n### Содержимое файлов ###\n")
        f.write(code)

    print(f"[✓] Сборка завершена. Результат в", output_file)

if __name__ == "__main__":
    main()
