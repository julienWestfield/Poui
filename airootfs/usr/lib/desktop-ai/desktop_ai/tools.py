"""What the AI is able to do, and the limits on it.

Safety model
------------
* Tools that change anything have `confirm` set. The app shows the exact action
  and only runs it after the person says yes. The model can't skip this step.
* The text shown for approval is built HERE from the real arguments, never from
  the model's own description of what it is about to do.
* File tools only work inside the home folder and refuse hidden files, where
  keys, passwords and browser profiles live.
* Nothing goes through a shell except `run_command`, which exists only in the
  terminal version and is always shown in full first.
"""
import os
import platform
import re
import shutil
import subprocess
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

MAX_RESULT = 6000


class ToolError(Exception):
    pass


@dataclass
class Tool:
    name: str
    description: str
    params: dict
    required: list
    run: Callable
    label: Callable                    # short present-tense text for the activity line
    confirm: Callable | None = None    # returns the approval text, or None for safe tools
    cli_only: bool = False

    def schema(self):
        return {"type": "function", "function": {
            "name": self.name, "description": self.description,
            "parameters": {"type": "object", "properties": self.params, "required": self.required}}}


def clean(text) -> str:
    """Drop control and direction-override characters that could disguise text."""
    return "".join(c for c in str(text)
                   if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cf", "Co", "Cs"))


def one_line(text) -> str:
    return " ".join(clean(text).split())


# ---------------------------------------------------------------- files

def home() -> Path:
    return Path.home().resolve()


def safe_path(raw: str) -> Path:
    raw = str(raw).strip()
    if not raw or "\0" in raw:
        raise ToolError("No file name was given.")
    p = Path(raw).expanduser()
    p = (p if p.is_absolute() else home() / p).resolve()
    if p != home() and home() not in p.parents:
        raise ToolError("I can only work with files inside your home folder.")
    if any(part.startswith(".") for part in p.relative_to(home()).parts):
        raise ToolError("Hidden files and folders are off limits, because they hold keys and settings.")
    return p


def existing(raw: str) -> Path:
    p = safe_path(raw)
    if not p.exists():
        raise ToolError(f"{short(p)} doesn't exist.")
    return p


def movable(raw: str) -> Path:
    # Resolve only the parent, so a link is moved itself rather than its target.
    raw_p = Path(str(raw).strip()).expanduser()
    raw_p = raw_p if raw_p.is_absolute() else home() / raw_p
    if raw_p.name in ("", ".", ".."):
        raise ToolError("That isn't a file or folder I can move.")
    p = safe_path(str(raw_p.parent)) / raw_p.name
    if p.name.startswith("."):
        raise ToolError("Hidden files and folders are off limits, because they hold keys and settings.")
    if p == home():
        raise ToolError("I won't move your whole home folder.")
    if not os.path.lexists(p):
        raise ToolError(f"{short(p)} doesn't exist.")
    return p


def short(p) -> str:
    try:
        return "~/" + str(Path(p).relative_to(home())) if Path(p) != home() else "~"
    except ValueError:
        return str(p)


def size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def list_folder(path="~"):
    p = existing(path)
    if not p.is_dir():
        raise ToolError(f"{short(p)} is a file, not a folder.")
    rows = []
    for c in sorted(p.iterdir(), key=lambda c: (not c.is_dir(), c.name.lower())):
        if c.name.startswith("."):
            continue
        try:
            rows.append(c.name + ("/" if c.is_dir() else f"  ({size(c.stat().st_size)})"))
        except OSError:
            rows.append(c.name)
    if not rows:
        return f"{short(p)} is empty."
    extra = f"\n…and {len(rows) - 150} more" if len(rows) > 150 else ""
    return f"{len(rows)} items in {short(p)}:\n" + "\n".join(rows[:150]) + extra


TEXT_LIMIT = 2_000_000


def find_files(query, folder="~", inside=False):
    root, q, hits, looked = existing(folder), str(query).lower().strip(), [], 0
    if not q:
        raise ToolError("Nothing to search for.")
    words = q.split()
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d != "node_modules"]
        for name in dirs + files:
            if name.startswith("."):
                continue
            looked += 1
            p = Path(base, name)
            if all(w in name.lower() for w in words):
                hits.append(short(p))
            elif inside and name in files:
                try:
                    if p.is_symlink() or p.stat().st_size > TEXT_LIMIT:
                        continue
                    data = p.read_bytes()
                    if b"\0" not in data[:4096] and q in data.decode("utf-8", "ignore").lower():
                        hits.append(short(p) + "  (text match)")
                except OSError:
                    pass
        if len(hits) >= 40 or looked > 200_000:
            break
    return "\n".join(hits[:40]) if hits else f"No files matching '{q}' in {short(root)}."


def read_file(path):
    p = existing(path)
    if not p.is_file():
        raise ToolError(f"{short(p)} isn't a regular file.")
    if p.suffix.lower() == ".pdf":
        r = subprocess.run(["pdftotext", "-l", "20", "--", str(p), "-"], capture_output=True, timeout=60)
        text = r.stdout.decode("utf-8", "replace")
        if not text.strip():
            raise ToolError("That PDF has no readable text. It may be a scan.")
    elif p.suffix.lower() in (".docx", ".odt"):
        text = office_text(p)
    else:
        with p.open("rb") as f:
            data = f.read(200_000)
        if b"\0" in data[:4096]:
            raise ToolError(f"{short(p)} isn't a text document.")
        text = data.decode("utf-8", "replace")
    if len(text) > MAX_RESULT - 200:
        return text[:MAX_RESULT - 200] + f"\n[Only the first part is shown; the file has {len(text)} characters.]"
    return text or "(empty file)"


def office_text(p: Path) -> str:
    import zipfile
    member = "word/document.xml" if p.suffix.lower() == ".docx" else "content.xml"
    try:
        with zipfile.ZipFile(p) as z:
            if z.getinfo(member).file_size > 50_000_000:
                raise ToolError("That document is too large to read.")
            xml = z.read(member).decode("utf-8", "replace")
    except (zipfile.BadZipFile, KeyError) as e:
        raise ToolError("That document looks damaged.") from e
    import html
    xml = re.sub(r"</(w:p|text:p|text:h)>", "\n", xml)
    return html.unescape(re.sub(r"<[^>]+>", "", xml))


def new_target(raw) -> Path:
    p = safe_path(raw)
    if p.exists():
        raise ToolError(f"{short(p)} already exists, and I don't overwrite files.")
    if not p.parent.is_dir():
        raise ToolError(f"The folder {short(p.parent)} doesn't exist yet.")
    return p


def write_file(path, text):
    p = new_target(path)
    with p.open("x", encoding="utf-8") as f:
        f.write(str(text))
    return f"Created {short(p)}."


def create_folder(path):
    p = safe_path(path)
    if p.exists():
        raise ToolError(f"{short(p)} already exists.")
    p.mkdir(parents=True)
    return f"Created the folder {short(p)}."


def move_plan(source, destination):
    src, dst = movable(source), safe_path(destination)
    if dst.is_dir():
        dst = dst / src.name
    return src, new_target(str(dst))


def move_file(source, destination):
    src, dst = move_plan(source, destination)
    shutil.move(str(src), str(dst))
    return f"Moved {short(src)} to {short(dst)}."


def trash_file(path):
    p = movable(path)
    run(["gio", "trash", "--", str(p)])
    return f"Moved {short(p)} to the Trash."


# ---------------------------------------------------------------- system

def run(cmd, timeout=60, **kw) -> str:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, errors="replace", **kw)
    except FileNotFoundError as e:
        raise ToolError(f"{cmd[0]} isn't installed.") from e
    except subprocess.TimeoutExpired as e:
        raise ToolError(f"{cmd[0]} took too long.") from e
    if r.returncode:
        raise ToolError((r.stderr or r.stdout).strip()[-500:] or f"{cmd[0]} failed.")
    return r.stdout.strip()


def desktop_apps() -> dict:
    """Map lower-case app names to their .desktop files, system and Flatpak."""
    import configparser
    apps = {}
    dirs = os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":")
    for d in [str(Path.home() / ".local/share"), *dirs]:
        for f in Path(d, "applications").glob("*.desktop"):
            c = configparser.RawConfigParser(strict=False)
            try:
                c.read(f, encoding="utf-8")
                e = c["Desktop Entry"]
            except (configparser.Error, KeyError, OSError, UnicodeError):
                continue
            if e.get("Type") == "Application" and e.get("NoDisplay", "false").lower() != "true":
                apps.setdefault(e.get("Name", f.stem).lower(), f)
    return apps


def find_app(name):
    apps, q = desktop_apps(), one_line(name).lower()
    if q in apps:
        return q, apps[q]
    near = sorted((n for n in apps if q and (q in n or n in q)), key=len)
    if not near:
        raise ToolError(f"I couldn't find an app called '{q}'.")
    return near[0], apps[near[0]]


def spawn(cmd):
    try:
        subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except FileNotFoundError as e:
        raise ToolError(f"{cmd[0]} isn't installed.") from e


def open_app(name):
    found, path = find_app(name)
    spawn(["gio", "launch", str(path)])
    return f"Opened {found}."


def web_url(url) -> str:
    url = one_line(url)
    if not re.fullmatch(r"https?://[^\s\"'<>\\]+", url):
        raise ToolError("I can only open http and https web addresses.")
    return url


def open_website(url):
    spawn(["xdg-open", web_url(url)])
    return "Opened the page in your browser."


RISKY_TO_OPEN = {".desktop", ".sh", ".run", ".appimage", ".py", ".jar", ".exe", ".msi"}


def openable(path) -> Path:
    p = existing(path)
    if p.is_file() and (p.suffix.lower() in RISKY_TO_OPEN or os.access(p, os.X_OK)):
        raise ToolError(f"{short(p)} is a program, so open it yourself if you trust it.")
    return p


def open_file(path):
    p = openable(path)
    spawn(["xdg-open", str(p)])
    return f"Opened {short(p)}."


def system_info():
    out = []
    try:
        rel = platform.freedesktop_os_release()
        out.append(f"System: {rel.get('PRETTY_NAME', 'Linux')}, kernel {platform.release()}")
    except OSError:
        out.append(f"Kernel: {platform.release()}")
    try:
        cpu = re.search(r"model name\s*:\s*(.+)", Path("/proc/cpuinfo").read_text())
        out.append(f"Processor: {cpu.group(1) if cpu else platform.machine()}, {os.cpu_count()} threads")
        mem = dict(re.findall(r"(\w+):\s+(\d+) kB", Path("/proc/meminfo").read_text()))
        out.append(f"Memory: {size(int(mem['MemAvailable']) * 1024)} free of {size(int(mem['MemTotal']) * 1024)}")
        out.append(f"Uptime: {float(Path('/proc/uptime').read_text().split()[0]) / 3600:.1f} hours")
    except (OSError, KeyError):
        pass
    d = shutil.disk_usage(home())
    out.append(f"Disk: {size(d.free)} free of {size(d.total)}")
    for bat in Path("/sys/class/power_supply").glob("BAT*"):
        try:
            out.append(f"Battery: {(bat / 'capacity').read_text().strip()}% "
                       f"({(bat / 'status').read_text().strip()})")
        except OSError:
            pass
    try:
        gpu = [l.split(": ", 1)[1] for l in run(["lspci"]).splitlines() if "VGA" in l or "3D controller" in l]
        out += [f"Graphics: {g}" for g in gpu]
    except ToolError:
        pass
    return "\n".join(out)


def percent(value) -> int:
    m = re.fullmatch(r"\s*(\d{1,3})\s*%?\s*", str(value))
    if not m or int(m[1]) > 100:
        raise ToolError("That needs a number from 0 to 100.")
    return int(m[1])


def on_off(value) -> bool:
    v = str(value).strip().lower()
    if v in ("on", "true", "yes", "1", "enable", "enabled"):
        return True
    if v in ("off", "false", "no", "0", "disable", "disabled"):
        return False
    raise ToolError("That needs to be 'on' or 'off'.")


POWER = {"power-saver": "Power saver", "balanced": "Balanced", "performance": "Performance"}


def setting_plan(setting, value):
    """Return (what will happen, command) for one setting change."""
    s = str(setting).strip().lower().replace(" ", "_").replace("-", "_")
    if s == "volume":
        n = percent(value)
        return f"Set the volume to {n}%", ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{n}%"]
    if s == "mute":
        on = on_off(value)
        return ("Mute" if on else "Unmute") + " the sound", ["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", str(int(on))]
    if s == "brightness":
        n = max(5, percent(value))     # never black out the screen
        return f"Set the screen brightness to {n}%", ["brightnessctl", "--class=backlight", "set", f"{n}%"]
    if s == "dark_mode":
        on = on_off(value)
        return ("Turn on dark mode" if on else "Turn on light mode"), [
            "plasma-apply-lookandfeel", "-a", "org.distro.dark" if on else "org.distro.desktop"]
    if s == "wifi":
        on = on_off(value)
        return f"Turn Wi-Fi {'on' if on else 'off'}", ["nmcli", "radio", "wifi", "on" if on else "off"]
    if s == "bluetooth":
        on = on_off(value)
        return f"Turn Bluetooth {'on' if on else 'off'}", ["bluetoothctl", "power", "on" if on else "off"]
    if s == "power_mode":
        v = str(value).strip().lower().replace(" ", "-").replace("_", "-")
        if v not in POWER:
            raise ToolError("Power mode can be power-saver, balanced or performance.")
        return f"Switch the power mode to {POWER[v]}", ["powerprofilesctl", "set", v]
    raise ToolError("I can change: volume, mute, brightness, dark_mode, wifi, bluetooth, power_mode.")


def change_setting(setting, value):
    text, cmd = setting_plan(setting, value)
    run(cmd)
    return f"Done: {text}."


def package(name) -> str:
    n = str(name).strip().lower()
    if not re.fullmatch(r"[a-z0-9@_+][a-z0-9@._+-]{0,80}", n):
        raise ToolError("That isn't a valid package name.")
    return n


def search_software(query):
    q = one_line(query)
    if not q or q.startswith("-"):
        raise ToolError("Nothing to search for.")
    try:
        out = run(["pacman", "-Ss", "--", *(re.escape(w) for w in q.split())])
    except ToolError as e:
        raise ToolError(f"Nothing in the software catalogue matches '{q}'.") from e
    lines, rows = out.splitlines(), []
    for i in range(0, len(lines) - 1, 2):
        repo_name = lines[i].split()[0].split("/", 1)[-1]
        rows.append((repo_name != q.lower(), len(repo_name),
                     f"{repo_name}{' [installed]' if '[installed' in lines[i] else ''}: {lines[i + 1].strip()}"))
    return "\n".join(r[2] for r in sorted(rows)[:15])


def known_package(name) -> str:
    n = package(name)
    try:
        run(["pacman", "-Si", "--", n])
    except ToolError as e:
        raise ToolError(f"There's no package called '{n}'. Use search_software to find the right name.") from e
    return n


def install_software(name):
    # A full -Syu, because Arch doesn't support installing against a stale system.
    n = known_package(name)
    run(["pkexec", "pacman", "-Syu", "--needed", "--noconfirm", "--", n], timeout=3600)
    return f"Installed {n}."


PROTECTED = {"base", "linux", "linux-firmware", "pacman", "systemd", "glibc", "grub", "sudo", "bash", "filesystem",
             "plasma-desktop", "plasma-workspace", "kwin", "sddm", "networkmanager", "mkinitcpio", "python", "ollama"}


def removable(name) -> str:
    n = package(name)
    if n in PROTECTED:
        raise ToolError(f"{n} is part of the system, so I won't remove it.")
    try:
        run(["pacman", "-Q", "--", n])
    except ToolError as e:
        raise ToolError(f"{n} isn't installed.") from e
    return n


def remove_software(name):
    n = removable(name)
    run(["pkexec", "pacman", "-Rs", "--noconfirm", "--", n], timeout=600)
    return f"Removed {n}."


# ---------------------------------------------------------------- terminal

DANGER = [
    (r"\brm\b.*\s-\w*[rf]|\brm\b.*--(recursive|force)", "deletes files permanently"),
    (r"\bfind\b.*(-delete|-exec)", "changes or deletes every file it finds"),
    (r"\b(dd|mkfs\S*|wipefs|fdisk|parted|sgdisk|shred|cryptsetup)\b", "can erase a disk"),
    (r">\s*/dev/(sd|nvme|vd|mmc)", "writes straight to a disk"),
    (r"\b(curl|wget)\b.*\|\s*(sudo\s+)?(ba|z|da)?sh\b|<\(\s*(curl|wget)", "runs a script from the internet"),
    (r"\b(sudo|pkexec|doas|su)\b", "runs with administrator rights"),
    (r"\b(chmod|chown)\b.*\s(-\w*R|--recursive)", "changes permissions on many files"),
    (r":\(\)\s*\{", "is a fork bomb that freezes the computer"),
    (r"\b(base64|xxd)\b.*\|\s*(ba|z)?sh\b|\beval\b", "hides what it really runs"),
]


def dangers(command: str) -> list[str]:
    return [why for pattern, why in DANGER if re.search(pattern, command)]


def run_command(command, reason=""):
    """Run an approved command, showing its output live."""
    p = subprocess.Popen(["bash", "-c", command], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, errors="replace")
    out = []
    try:
        for line in p.stdout:
            print(line, end="", flush=True)
            out.append(line)
        code = p.wait()
    except KeyboardInterrupt:
        p.terminate()
        p.wait()
        raise ToolError("You stopped the command.") from None
    finally:
        p.stdout.close()
    return f"Exit code {code}.\n" + "".join(out)[-MAX_RESULT + 200:]


# ---------------------------------------------------------------- registry

def S(d, **kw):
    return {"type": "string", "description": d, **kw}


def preview(text, n=600):
    text = clean(text)
    return text if len(text) <= n else text[:n] + f"\n… and {len(text) - n} more characters"


def _move_text(source, destination):
    a, b = move_plan(source, destination)
    return f"Move {short(a)}\nto {short(b)}"


TOOLS = [
    Tool("find_files", "Find files in the user's home folder by name, or by the text inside them.",
         {"query": S("words to look for"), "folder": S("folder to search, default ~"),
          "inside": {"type": "boolean", "description": "also search the text inside files"}},
         ["query"], find_files, lambda query="", **_: f"Searching for “{query}”"),
    Tool("list_folder", "List what is in a folder.", {"path": S("folder, e.g. ~/Documents")},
         ["path"], list_folder, lambda path="~", **_: f"Looking in {path}"),
    Tool("read_file", "Read a text, PDF, DOCX or ODT file so you can summarise it or answer questions about it.",
         {"path": S("file path")}, ["path"], read_file, lambda path="", **_: f"Reading {path}"),
    Tool("write_file", "Create a NEW text file. Cannot overwrite.",
         {"path": S("new file path"), "text": S("full contents")}, ["path", "text"], write_file,
         lambda path="", **_: f"Creating {path}",
         lambda path, text: f"Create {short(new_target(path))} containing:\n\n{preview(text)}"),
    Tool("create_folder", "Create a folder.", {"path": S("folder path")}, ["path"], create_folder,
         lambda path="", **_: f"Creating {path}", lambda path: f"Create the folder {short(safe_path(path))}"),
    Tool("move_file", "Move or rename one file or folder.",
         {"source": S("current path"), "destination": S("new path or target folder")},
         ["source", "destination"], move_file, lambda source="", **_: f"Moving {source}", _move_text),
    Tool("trash_file", "Move one file or folder to the Trash.", {"path": S("path")}, ["path"], trash_file,
         lambda path="", **_: f"Trashing {path}", lambda path: f"Move {short(movable(path))} to the Trash"),
    Tool("open_app", "Open an installed application by name.", {"name": S("app name, e.g. Firefox")},
         ["name"], open_app, lambda name="", **_: f"Opening {name}"),
    Tool("open_file", "Open a document, picture or folder in its normal app.", {"path": S("path")},
         ["path"], open_file, lambda path="", **_: f"Opening {path}", lambda path: f"Open {short(openable(path))}"),
    Tool("open_website", "Open a web page in the browser.", {"url": S("full https address")},
         ["url"], open_website, lambda **_: "Opening a web page", lambda url: f"Open this page in your browser:\n{web_url(url)}"),
    Tool("system_info", "Get processor, memory, disk, battery and graphics details of this computer.",
         {}, [], system_info, lambda **_: "Checking this computer"),
    Tool("change_setting", "Change one system setting.",
         {"setting": S("which setting", enum=["volume", "mute", "brightness", "dark_mode", "wifi", "bluetooth", "power_mode"]),
          "value": S("0-100, on/off, or power-saver/balanced/performance")},
         ["setting", "value"], change_setting, lambda setting="", **_: f"Changing {str(setting).replace('_', ' ')}",
         lambda setting, value: setting_plan(setting, value)[0]),
    Tool("search_software", "Search the software catalogue for a package name.", {"query": S("app or keyword")},
         ["query"], search_software, lambda query="", **_: f"Searching software for “{query}”"),
    Tool("install_software", "Install a package by its exact name.", {"name": S("exact package name")},
         ["name"], install_software, lambda name="", **_: f"Installing {name}",
         lambda name: f"Install {known_package(name)}\nThis also installs any pending system updates. You'll be asked for your password."),
    Tool("remove_software", "Uninstall a package.", {"name": S("exact package name")},
         ["name"], remove_software, lambda name="", **_: f"Removing {name}",
         lambda name: f"Uninstall {removable(name)}\nYou'll be asked for your password."),
    Tool("run_command", "Run one bash command in the user's terminal.",
         {"command": S("the command"), "reason": S("one short sentence on what it does")},
         ["command"], run_command, lambda **_: "Running a command",
         lambda command, reason="": one_line(command) if "\n" not in str(command).strip() else clean(command).strip(),
         cli_only=True),
]
BY_NAME = {t.name: t for t in TOOLS}
