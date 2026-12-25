# Poui

An Arch-based Linux desktop with a private AI built in. Slim menu bar on top, floating dock below, window buttons on the left, and original artwork. "Poui" is a placeholder name.

**Status: first version, 0.1.** The ISO has not been built or booted yet. Try it in a virtual machine first, and don't use the installer on a computer whose files you need.

## Build it with GitHub (nothing to install)

1. On github.com, make a new **public** repository. Public matters: builds are free, and private accounts have too little storage for the ISO.
2. Choose **uploading an existing file**. GitHub takes 100 files at a time, so do it in two goes: drag in the `airootfs` folder and commit, then use **Add file > Upload files** to drag in everything else from inside `poui-linux` and commit.
3. Check that the repository shows a `.github` folder. File managers hide it. If it's missing, choose **Add file > Create new file**, name it `.github/workflows/build.yml`, and paste in the contents of `github-workflow-copy.yml`.
4. Open **Actions > Build ISO > Run workflow**.
5. When it finishes, open the run and download **iso** from the Artifacts list. **boot-pictures** has screenshots of it starting up in a virtual machine.

If a build fails, open the red step and copy its last 30 lines or so. That is enough to work out what to fix.

## Or build it on your own computer

Any Linux machine with Docker and about 40 GB free:

    bash build-in-docker.sh

The ISO appears in `out/`.

## Try it

- **Virtual machine:** give it 6 GB of memory or more, UEFI firmware and 3D acceleration.
- **USB stick:** write the ISO with Fedora Media Writer, balenaEtcher or Ventoy, and boot from it. Nothing on the computer changes unless you open **Install**.
- Turn off Secure Boot in the firmware settings. This version isn't signed for it.

## Shortcuts

| Keys | What it does |
| --- | --- |
| Super + Space | Find and open anything |
| Super + Shift + Space | Open or hide the assistant |
| Super + W | See all windows |
| `ai …` in the terminal | Turn plain English into a command |

## The assistant

It uses [Ollama](https://ollama.com) with the `qwen3:4b` model (Apache 2.0 licence), entirely on the computer.

| It can | Does it ask first? |
| --- | --- |
| Answer questions, search and read files, check the system, open apps | No |
| Create, move or trash files, open files and web pages | Yes |
| Change volume, brightness, dark mode, Wi-Fi, Bluetooth, power mode | Yes |
| Install or remove software | Yes, plus your password |
| Run terminal commands (terminal version only) | Yes, with a second check for risky ones |

It can't leave your home folder, touch hidden files, or overwrite anything. It is a small model, so it will sometimes be wrong. Check anything important.

To use another model, change `AI_MODEL` in `distro.conf` before building, or edit `/etc/desktop-ai.conf` on a running system and run `ollama pull <model>`.

## Make it yours

| To change | Edit |
| --- | --- |
| Name, version, AI model | `distro.conf` |
| Which apps are included | `packages.txt` |
| Icons, logo, wallpapers | `art/generate.py`, then run it |
| Dock and menu bar | `airootfs/usr/share/plasma/look-and-feel/*/contents/layouts/` |
| Default settings for new users | `airootfs/etc/skel/.config/` |
| What the AI can do | `airootfs/usr/lib/desktop-ai/desktop_ai/tools.py` |
| Installer | `airootfs/etc/calamares/` |

Run the tests with `python3 -m unittest discover tests`.

## Known gaps in 0.1

- No disk encryption option in the installer.
- No Secure Boot.
- NVIDIA cards use the open drivers. For the proprietary one, install `nvidia-open` afterwards.
- Installed systems get updates straight from Arch. Changes to this project's own files don't reach them yet; that needs a package repository.

## Before a public release

Choose a final name and check it for trademarks. Arch's trademark policy also limits using its name and logo, so describe the distro as "Arch-based" rather than putting Arch in the name. Publish the source, because many of the included programs use the GPL.
