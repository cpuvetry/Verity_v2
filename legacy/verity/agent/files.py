"""Пошук файлів і ігор, завантаження в карантин, розпаковка, копіювання з резервною копією."""
import datetime
import os
import re
import shutil
import sys
import time
import zipfile
from pathlib import Path
from urllib.parse import urlparse, unquote

from ..tools import DENY_NAME_RE, ToolError, safe_path
from .registry import AgentTool
from .safety import (AgentError, clean_filename, dest_is_blocked, file_risk, open_url, sha256_of, check_url)

DATA = Path.home() / ".verity"
DOWNLOAD_DIR = DATA / "downloads"
BACKUP_DIR = DATA / "backups"
MAX_DOWNLOAD = 200 * 1024 * 1024
MAX_UNZIP_TOTAL = 1500 * 1024 * 1024
MAX_UNZIP_FILES = 5000
SKIP_DIRS = {"windows", "$recycle.bin", "system volume information", "appdata", ".git", "node_modules", "programdata",
             "$windows.~bt", "recovery", "perflogs", "__pycache__", "winsxs"}
IS_WIN = sys.platform.startswith("win")


def _mb(n):
    return f"{n / 1048576:.1f} МБ"


# ============================================================
#  Пошук
# ============================================================
def game_libraries():
    """Папки, де зазвичай лежать ігри: Steam (з libraryfolders.vdf), Epic та поширені теки на всіх дисках."""
    out = []
    pf = [os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), os.environ.get("ProgramFiles", r"C:\Program Files")]
    for base in pf:
        out += [Path(base) / "Steam" / "steamapps" / "common", Path(base) / "Epic Games"]
        vdf = Path(base) / "Steam" / "steamapps" / "libraryfolders.vdf"
        try:
            for m in re.finditer(r'"path"\s+"([^"]+)"', vdf.read_text(encoding="utf-8", errors="ignore")):
                out.append(Path(m.group(1).replace("\\\\", "\\")) / "steamapps" / "common")
        except Exception:
            pass
    for letter in "CDEFGH":
        d = Path(f"{letter}:\\")
        out += [d / "SteamLibrary" / "steamapps" / "common", d / "Games", d / "Epic Games", d / "Program Files" / "Epic Games"]
    seen, res = set(), []
    for p in out:
        try:
            if p.exists() and str(p).lower() not in seen:
                seen.add(str(p).lower())
                res.append(p)
        except OSError:
            continue
    return res


def default_roots():
    home = Path.home()
    r = [home / "Desktop", home / "Documents", home / "Downloads", home / "OneDrive" / "Desktop"]
    return [p for p in r if p.exists()] + game_libraries()


def resolve_location(location):
    loc = str(location or "").strip().strip('"')
    if not loc:
        return default_roots(), 5
    if loc.lower() in ("games", "ігри", "игры"):
        return game_libraries(), 4
    m = re.fullmatch(r"([A-Za-z]):?[\\/]*", loc)
    if m:
        d = Path(f"{m.group(1).upper()}:\\")
        if not d.exists():
            raise AgentError(f"диск {m.group(1).upper()}: недоступний")
        return [d], 4
    p = Path(loc).expanduser()
    if not p.is_absolute() or not p.exists():
        raise AgentError("вкажи наявну папку з повним шляхом, диск (D) або слово games")
    return [p], 6


def find(name, roots, depth, kind="any", limit=15, max_seconds=8.0, cancel=None):
    """Обхід у ширину з обмеженнями за часом, глибиною й кількістю. Повертає (результати, обрізано_чи_ні)."""
    tokens = [t for t in re.split(r"\W+", name.lower()) if t]
    if not tokens:
        raise AgentError("порожня назва")
    deadline = time.time() + max_seconds
    found, scanned, cut = [], 0, False
    queue = [(Path(r), 0) for r in roots]
    while queue:
        if (cancel is not None and cancel.is_set()) or time.time() > deadline or scanned > 60000:
            cut = True
            break
        cur, d = queue.pop(0)
        try:
            with os.scandir(cur) as it:
                entries = list(it)
        except (OSError, PermissionError):
            continue
        scanned += 1
        for e in entries:
            low = e.name.lower()
            try:
                is_dir = e.is_dir(follow_symlinks=False)
            except OSError:
                continue
            if all(t in low for t in tokens) and not DENY_NAME_RE.search(e.name):
                if kind == "any" or (kind == "folder" and is_dir) or (kind == "file" and not is_dir):
                    found.append((Path(e.path), is_dir))
                    if len(found) >= limit:
                        return found, True
            if is_dir and d < depth and low not in SKIP_DIRS:
                queue.append((Path(e.path), d + 1))
    return found, cut


def find_files_or_folders(ctx, name, location="", kind="any"):
    roots, depth = resolve_location(location)
    if not roots:
        raise AgentError("не знайшов, де шукати. Вкажи диск чи папку")
    k = kind if kind in ("any", "file", "folder") else "any"
    found, cut = find(str(name)[:80], roots, depth, k, cancel=ctx.cancel)
    if not found:
        return "Нічого не знайшов" + (" (пошук обмежений за часом, уточни папку чи диск)." if cut else ".")
    lines = []
    for p, is_dir in found:
        ctx.known_dirs.append(str(p if is_dir else p.parent))
        try:
            st = p.stat()
            info = "папка" if is_dir else f"файл, {_mb(st.st_size)}"
            lines.append(f"[{info}] {p}  ({datetime.datetime.fromtimestamp(st.st_mtime):%Y-%m-%d})")
        except OSError:
            lines.append(f"[{'папка' if is_dir else 'файл'}] {p}")
    return "\n".join(lines) + ("\n(є ще, пошук обмежено)" if cut else "")


# ============================================================
#  Безпечні дії з файлами
# ============================================================
def _resolve_src(raw):
    p = Path(str(raw).strip().strip('"')).expanduser()
    try:
        rp = p.resolve()
        if rp.is_relative_to(DOWNLOAD_DIR.resolve()):
            if not rp.exists():
                raise AgentError("такого файлу немає")
            return rp
    except (OSError, ValueError):
        pass
    try:
        return safe_path(str(p))
    except ToolError as e:
        raise AgentError(str(e))


def _download(ctx, source, filename=""):
    url = check_url(source)
    ctx.check_cancel()
    with open_url(url) as r:                                 # лише заголовки, щоб показати дані до підтвердження
        length = int(r.headers.get("Content-Length") or 0)
        disp = r.headers.get("Content-Disposition") or ""
        final = r.geturl()
    m = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)"?', disp, re.I)
    name = clean_filename(filename or (unquote(m.group(1)) if m else "") or unquote(Path(urlparse(final).path).name), "download.bin")
    if length > MAX_DOWNLOAD:
        raise AgentError(f"файл завеликий ({_mb(length)}), ліміт {_mb(MAX_DOWNLOAD)}")
    risk = file_risk(name)
    note = {"high": "\n\n⛔ ЦЕ ВИКОНУВАНИЙ ФАЙЛ (програма чи скрипт). Він може пошкодити комп'ютер. Дозволяй лише якщо повністю довіряєш сайту.",
            "medium": "\n\n⚠ Це системна бібліотека (dll чи схоже). Завантажуй лише з офіційного джерела.",
            "low": ""}[risk]
    host = urlparse(final).hostname
    text = (f"Завантажити файл?\n\nСайт: {host}\nФайл: {name}\nРозмір: {_mb(length) if length else 'невідомий'}\n"
            f"Збережу в карантин: {DOWNLOAD_DIR}\nНічого не запускатиметься автоматично.{note}")
    if not ctx.confirm(text):
        return "Користувач відмовив у завантаженні."
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    dest = DOWNLOAD_DIR / name
    i = 1
    while dest.exists():
        dest = DOWNLOAD_DIR / f"{Path(name).stem}_{i}{Path(name).suffix}"
        i += 1
    got = 0
    try:
        with open_url(url) as r, open(dest, "wb") as f:
            while True:
                ctx.check_cancel()
                chunk = r.read(1 << 16)
                if not chunk:
                    break
                got += len(chunk)
                if got > MAX_DOWNLOAD:
                    raise AgentError("файл виявився завеликим, перервано")
                f.write(chunk)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    return f"Завантажено: {dest}\nРозмір: {_mb(got)}\nSHA-256: {sha256_of(dest)}\nФайл лежить у карантині, нічого не запущено."


def _unzip(ctx, source, destination=""):
    src = _resolve_src(source)
    if src.suffix.lower() != ".zip":
        raise AgentError("вмію розпаковувати лише .zip (для 7z/rar попроси користувача розпакувати самому)")
    dest = Path(destination).expanduser() if destination else DOWNLOAD_DIR / (src.stem + "_unzipped")
    if destination and not _dest_allowed(ctx, dest):
        raise AgentError("сюди розпаковувати не можна")
    try:
        zf = zipfile.ZipFile(src)
    except zipfile.BadZipFile:
        raise AgentError("архів пошкоджений")
    with zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        total = sum(i.file_size for i in infos)
        if len(infos) > MAX_UNZIP_FILES or total > MAX_UNZIP_TOTAL:
            raise AgentError("архів надто великий або має забагато файлів")
        root = dest.resolve()
        for i in infos:
            target = (root / i.filename).resolve()
            if not target.is_relative_to(root) or i.filename.startswith(("/", "\\")) or ".." in Path(i.filename).parts:
                raise AgentError("архів містить небезпечні шляхи, розпаковку скасовано")
        exes = sum(1 for i in infos if file_risk(i.filename) == "high")
        text = (f"Розпакувати архів?\n\nАрхів: {src.name}\nФайлів: {len(infos)}, разом {_mb(total)}\nКуди: {dest}"
                + (f"\n\n⛔ Усередині {exes} виконуваних файлів (exe/bat/скрипти). Вони не запускатимуться автоматично." if exes else ""))
        if not ctx.confirm(text):
            return "Користувач відмовив у розпаковці."
        done = 0
        for i in infos:
            ctx.check_cancel()
            target = (root / i.filename).resolve()
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(i) as s, open(target, "wb") as d:
                while True:
                    chunk = s.read(1 << 16)
                    if not chunk:
                        break
                    done += len(chunk)
                    if done > MAX_UNZIP_TOTAL:
                        raise AgentError("перевищено ліміт розміру під час розпаковки")
                    d.write(chunk)
    ctx.known_dirs.append(str(dest))
    return f"Розпаковано {len(infos)} файлів у {dest}."


def _dest_allowed(ctx, dest):
    """Куди можна писати: карантин, папки, знайдені пошуком, або домашня папка. Ніколи системні й службові."""
    try:
        rd = Path(dest).expanduser().resolve()
    except OSError:
        return False
    if dest_is_blocked(rd):
        return False
    low = [x.lower() for x in rd.parts]
    if any(p in low for p in (".ssh", ".gnupg", ".aws", "appdata")):
        return False
    try:
        if rd.is_relative_to(DOWNLOAD_DIR.resolve()):
            return True
        if ".verity" in low:
            return False
        for k in ctx.known_dirs:
            if rd.is_relative_to(Path(k).resolve()):
                return True
        return rd.is_relative_to(Path.home().resolve())
    except (OSError, ValueError):
        return False


def _copy(ctx, source, destination):
    src = _resolve_src(source)
    if not src.is_file():
        raise AgentError("копіювати можна лише окремі файли")
    dst = Path(str(destination).strip().strip('"')).expanduser()
    if dst.is_dir() or str(destination).endswith(("\\", "/")):
        dst = dst / src.name
    if not _dest_allowed(ctx, dst):
        raise AgentError("сюди копіювати не можна: це системна папка, чужа для користувача чи не знайдена пошуком. "
                         "Спершу знайди папку програми через find_files_or_folders")
    if not dst.parent.exists():
        raise AgentError("папки призначення немає")
    risk, h = file_risk(src.name), sha256_of(src)
    over = dst.exists()
    text = (f"Скопіювати файл?\n\nЗвідки: {src}\nКуди: {dst}\nSHA-256: {h[:16]}…\n"
            + ("Існуючий файл буде замінено (зроблю резервну копію).\n" if over else "")
            + ("\n⛔ Це виконуваний файл." if risk == "high" else "\n⚠ Це бібліотека." if risk == "medium" else ""))
    if not ctx.confirm(text):
        return "Користувач відмовив у копіюванні."
    backup = None
    if over:
        backup = BACKUP_DIR / datetime.datetime.now().strftime("%Y%m%d_%H%M%S") / dst.name
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(dst, backup)
    try:
        shutil.copy2(src, dst)
    except PermissionError:
        raise AgentError("немає прав на запис у цю папку (Windows захищає її). Нічого не змінено")
    if ctx.undo_fn:
        def undo(dst=dst, backup=backup):
            if backup and backup.exists():
                shutil.copy2(backup, dst)
            elif dst.exists():
                dst.unlink()
        ctx.undo_fn(undo)
    return f"Скопійовано в {dst}." + (f" Стару версію збережено: {backup}" if backup else "")


def safe_file_action(ctx, action, source, destination="", filename=""):
    a = str(action).strip().lower()
    if a == "download":
        return _download(ctx, source, filename)
    if a == "unzip":
        return _unzip(ctx, source, destination)
    if a == "copy":
        if not destination:
            raise AgentError("для copy потрібне destination")
        return _copy(ctx, source, destination)
    raise AgentError("дії: download, unzip, copy")


def register(agent):
    S = lambda d: {"type": "string", "description": d}
    agent.registry.add(AgentTool(
        "find_files_or_folders", "Знайти папку гри/програми або файл (dll, exe, лог) за частиною назви. location: порожньо (стільниця, документи, завантаження, бібліотеки ігор Steam/Epic), літера диска (D), слово games або повний шлях.",
        {"name": S("частина назви"), "location": S("де шукати, необов'язково"),
         "kind": {"type": "string", "enum": ["any", "file", "folder"], "description": "що шукати"}},
        find_files_or_folders, required=("name",), label="Шукаю файли…"))
    agent.registry.add(AgentTool(
        "safe_file_action", "Дії з файлами, кожну підтверджує користувач: download (завантажити за https-адресою в карантин), unzip (розпакувати .zip), copy (скопіювати файл у папку програми чи гри, знайдену пошуком; стару версію резервується).",
        {"action": {"type": "string", "enum": ["download", "unzip", "copy"], "description": "дія"},
         "source": S("адреса (для download) або шлях до файлу"), "destination": S("куди (для copy, unzip)"),
         "filename": S("ім'я файлу (для download), необов'язково")},
        safe_file_action, level="confirm", required=("action", "source"), label="Готую дію з файлом…"))
