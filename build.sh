#!/bin/bash
# Builds the ISO. Must run as root on Arch Linux (a container is fine).
# Most people should use GitHub Actions or build-in-docker.sh instead.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
SRC=$PWD
MODEL_OVERRIDE=${BUNDLE_MODEL:-}
. ./distro.conf
BUNDLE_MODEL=${MODEL_OVERRIDE:-$BUNDLE_MODEL}
WORK=${WORK:-/var/tmp/distro-build}
OUT=${OUT:-$SRC/out}
PROFILE=$WORK/profile
REPO=$WORK/repo

step() { printf '\n\033[1;33m==> %s\033[0m\n' "$*"; }
die() { printf '\033[1;31mError: %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || die "run this as root"
command -v pacman >/dev/null || die "this needs Arch Linux. Use build-in-docker.sh instead."
[[ $DISTRO_ID =~ ^[a-z][a-z0-9_-]*$ ]] || die "DISTRO_ID must be lower case with no spaces"
case "$WORK" in /|/usr*|/etc*|/home) die "unsafe WORK folder: $WORK";; esac

step "Preparing build tools"
pacman -Syu --noconfirm --needed archiso base-devel librsvg git
rm -rf "$WORK"
mkdir -p "$REPO" "$OUT"

step "Checking the package list against Arch's current repositories"
packages=() missing=()
while read -r line; do
  name=${line%%#*}; name=${name//[[:space:]]/}
  [ -n "$name" ] || continue
  if pacman -Si "${name#\?}" >/dev/null 2>&1; then packages+=("${name#\?}")
  elif [[ $name == \?* ]]; then echo "  skipping ${name#\?} (no longer in Arch)"
  else missing+=("$name"); fi
done < packages.txt
[ ${#missing[@]} = 0 ] || die "these packages aren't in Arch any more: ${missing[*]}. Fix them in packages.txt."
echo "  ${#packages[@]} packages found"

step "Building the installer from source"
id builder >/dev/null 2>&1 || useradd -m builder
echo 'builder ALL=(ALL) NOPASSWD: /usr/bin/pacman' > /etc/sudoers.d/builder
cp -r calamares "$WORK/calamares"
chown -R builder "$WORK/calamares"
(cd "$WORK/calamares" && MAKEFLAGS="-j$(nproc)" runuser -u builder -- makepkg -s --noconfirm)
find "$WORK/calamares" -maxdepth 1 -name 'calamares-[0-9]*.pkg.tar.zst' -exec cp {} "$REPO/" \;
repo-add "$REPO/distro-local.db.tar.gz" "$REPO"/*.pkg.tar.zst

step "Assembling the profile"
# Start from Arch's own up-to-date boot setup, but none of its rescue-CD services.
cp -r /usr/share/archiso/configs/releng "$PROFILE"
mv "$PROFILE/airootfs" "$WORK/releng-airootfs"
mkdir "$PROFILE/airootfs"
(cd "$WORK/releng-airootfs"
 for keep in etc/passwd etc/shadow etc/gshadow etc/group etc/mkinitcpio.conf.d etc/mkinitcpio.d \
   etc/pacman.d/hooks/uncomment-mirrors.hook \
   etc/systemd/system/etc-pacman.d-gnupg.mount etc/systemd/system/pacman-init.service \
   etc/systemd/system/multi-user.target.wants/pacman-init.service; do
   if [ -e "$keep" ] || [ -L "$keep" ]; then cp -a --parents "$keep" "$PROFILE/airootfs/"; fi
 done)
cp -r "$SRC/airootfs/." "$PROFILE/airootfs/"
# Stored without its leading dot, because browsers' upload windows skip hidden folders.
[ -f "$PROFILE/airootfs/etc/skel/config/kdeglobals" ] || die "airootfs/etc/skel/config is missing. Upload it and try again."
mv "$PROFILE/airootfs/etc/skel/config" "$PROFILE/airootfs/etc/skel/.config"
printf '%s\n' "${packages[@]}" calamares > "$PROFILE/packages.x86_64"
printf '\n[distro-local]\nSigLevel = Optional TrustAll\nServer = file://%s\n' "$REPO" >> "$PROFILE/pacman.conf"

# Fill in the name everywhere
esc() { printf '%s' "$1" | sed 's/[&|\\]/\\&/g'; }
grep -rIlE '@(NAME|ID|VERSION|URL)@' "$PROFILE/airootfs/etc/calamares" "$PROFILE/airootfs/usr/share/applications" |
  xargs -r sed -i "s|@NAME@|$(esc "$DISTRO_NAME")|g; s|@ID@|$DISTRO_ID|g; s|@VERSION@|$(esc "$DISTRO_VERSION")|g; s|@URL@|$(esc "$DISTRO_URL")|g"
{ for v in DISTRO_NAME DISTRO_ID DISTRO_VERSION DISTRO_URL; do printf '%s=%q\n' "$v" "${!v}"; done; } \
  > "$PROFILE/airootfs/usr/lib/distro/release.conf"
sed -i "s|^model = .*|model = $(esc "$AI_MODEL")|" "$PROFILE/airootfs/etc/desktop-ai.conf"

# Boot menus: rename, and drop the screen-reader entry, which needs packages we don't ship
for d in syslinux efiboot grub; do
  [ -d "$PROFILE/$d" ] || continue
  find "$PROFILE/$d" -type f \( -name '*.cfg' -o -name '*.conf' \) -exec \
    sed -i "s|Arch Linux install medium|$(esc "$DISTRO_NAME") $(esc "$DISTRO_VERSION")|g; s|Arch Linux|$(esc "$DISTRO_NAME")|g" {} +
  find "$PROFILE/$d" -type f -name '*speech*' -path '*loader/entries*' -delete
done
if [ -f "$PROFILE/syslinux/splash.png" ]; then
  rsvg-convert -w 640 -h 480 --keep-aspect-ratio --page-width 640 --page-height 480 --left 80 -b '#17324A' \
    -o "$PROFILE/syslinux/splash.png" "$SRC/airootfs/usr/share/icons/Poui/scalable/places/distro-logo.svg" || true
fi

cat >> "$PROFILE/profiledef.sh" <<PROF

# --- added by build.sh ---
iso_name="$DISTRO_ID"
iso_label="$(printf '%s' "$DISTRO_ID" | tr '[:lower:]-' '[:upper:]_' | cut -c1-20)_$(date +%Y%m)"
iso_publisher="$DISTRO_NAME"
iso_application="$DISTRO_NAME live system and installer"
iso_version="$DISTRO_VERSION-$(date +%Y.%m.%d)"
airootfs_image_tool_options=('-comp' 'zstd' '-Xcompression-level' '15' '-b' '1M')
file_permissions=(
  ["/etc/shadow"]="0:0:400"
  ["/usr/bin/ai"]="0:0:755"
  ["/usr/bin/ai-assistant"]="0:0:755"
  ["/usr/bin/distro-installer"]="0:0:755"
  ["/usr/lib/distro/apply-branding"]="0:0:755"
  ["/usr/lib/distro/build-setup"]="0:0:755"
  ["/usr/lib/distro/install-prepare"]="0:0:755"
  ["/usr/lib/distro/install-finish"]="0:0:755"
)
PROF

if [ "$BUNDLE_MODEL" = yes ]; then
  step "Downloading the AI model ($AI_MODEL)"
  pacman -S --noconfirm --needed ollama
  mkdir -p "$PROFILE/airootfs/var/lib/ollama/models"
  OLLAMA_MODELS="$PROFILE/airootfs/var/lib/ollama/models" OLLAMA_HOST=127.0.0.1:11999 HOME=/root ollama serve \
    > "$WORK/ollama.log" 2>&1 &
  server=$!
  trap 'kill $server 2>/dev/null || true' EXIT
  for _ in $(seq 30); do OLLAMA_HOST=127.0.0.1:11999 ollama list >/dev/null 2>&1 && break; sleep 1; done
  OLLAMA_HOST=127.0.0.1:11999 ollama pull "$AI_MODEL" > "$WORK/pull.log" 2>&1 ||
    { tail -c 600 "$WORK/pull.log"; die "couldn't download $AI_MODEL"; }
  kill "$server"; wait "$server" 2>/dev/null || true
  trap - EXIT
  du -sh "$PROFILE/airootfs/var/lib/ollama/models"
fi

step "Building the ISO (the slow part)"
mkarchiso -v -w "$WORK/iso" -o "$OUT" "$PROFILE"
iso=$(find "$OUT" -maxdepth 1 -name "$DISTRO_ID-*.iso" -printf '%T@ %p\n' | sort -n | tail -n1 | cut -d' ' -f2-)
(cd "$OUT" && sha256sum "$(basename "$iso")" > "$(basename "$iso").sha256")
step "Finished: $iso ($(du -h "$iso" | cut -f1))"
