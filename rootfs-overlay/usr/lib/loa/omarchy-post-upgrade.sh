#!/bin/sh
# PostTransaction for the omarchy/omarchy-settings packages (95-loa-omarchy.hook):
#  1. re-apply /usr/share/loa/omarchy/patches/*.patch (the package update just
#     replaced the patched files); a patch that no longer applies is reported;
#  1b. make Omarchy's default/hypr/omarchy.lua load the device settings
#     (/usr/share/loa/hypr/loa.lua) as its last step: appended, not patched, so
#     it doesn't depend on the lines Omarchy ends the file with;
#  2. mark the migrations in /usr/share/loa/omarchy/migrations-skip as done
#     (LOA_NO_HOME=1, set by an overlay update: nothing is written under /home,
#     the ones still to mark are listed);
#  3. list pending migrations that touch boot, kernel modules, sshd or groups,
#     for review before `omarchy-migrate` runs them (Omarchy up to 4.5 detects
#     this tablet as a Snapdragon laptop, aarch64-qualcomm; 4.6 as plain aarch64,
#     because it asks for UEFI and this tablet has none);
#  4. drop /usr/local/bin links into /usr/share/omarchy/bin left by the copied
#     (pre-package) install: the package puts its commands in /usr/bin, and
#     links to commands upstream has since removed would dangle;
#  5. hide the menu's install entries that can't work on this tablet
#     (omarchy-menu-audit.py: packages missing for aarch64, menu-hide).
# Never fails the transaction.
L=/usr/share/loa/omarchy

# Paths in the patches are relative to the Omarchy tree; its bin/ is a set of
# links to /usr/bin, so bin/ patches apply with base /usr. No fuzz: a fuzzy
# match would apply an already-applied hunk a second time elsewhere. -f, not
# --batch: --batch turns a patch that "looks reversed" around by itself, which
# defeats the already-applied check.
P="-p1 -s -f --fuzz=0"
for p in "$L"/patches/*.patch; do
    [ -f "$p" ] || continue
    n=$(basename "$p")
    done=""
    for base in /usr/share/omarchy /usr; do
        if patch -d $base $P -R --dry-run < "$p" >/dev/null 2>&1; then
            done=1; break
        fi
        if patch -d $base $P --dry-run < "$p" >/dev/null 2>&1; then
            patch -d $base $P --no-backup-if-mismatch -r - < "$p" >/dev/null 2>&1 &&
                { echo "LoA: applied $n"; done=1; break; }
        fi
    done
    [ -n "$done" ] || echo "LoA: WARNING: $n no longer applies to this Omarchy (fixed upstream? update $L/patches)"
done

# Omarchy has no system include point for Hyprland settings. The loader goes at
# the end of its defaults: after them, before the user's ~/.config/hypr files.
# LOA_OMARCHY_LUA overrides the target (for testing on a copy).
O=${LOA_OMARCHY_LUA:-/usr/share/omarchy/default/hypr/omarchy.lua}
if [ -f "$O" ] && ! grep -qF /usr/share/loa/hypr/loa.lua "$O"; then
    { [ -z "$(tail -c 1 "$O")" ] || echo
      cat <<'EOF'

-- LoA device settings (tablet panel, touch, pen, keys, session processes),
-- added by /usr/lib/loa/omarchy-post-upgrade.sh. The user's files still win.
local loa = "/usr/share/loa/hypr/loa.lua"
local loa_file = io.open(loa, "r")
if loa_file then
  loa_file:close()
  dofile(loa)
end
EOF
    } >> "$O" && echo "LoA: omarchy.lua loads the device settings" ||
        echo "LoA: WARNING: could not add the device settings loader to $O"
fi

for home in /home/*; do
    st=$home/.local/state/omarchy
    [ -d "$st" ] || continue
    owner=$(stat -c %u:%g "$home")
    [ -n "${LOA_NO_HOME:-}" ] || install -d -o "${owner%:*}" -g "${owner#*:}" "$st/migrations"
    grep -v '^#' "$L/migrations-skip" | while read -r id reason; do
        [ -n "$id" ] && [ -f "/usr/share/omarchy/migrations/$id.sh" ] && [ ! -e "$st/migrations/$id.sh" ] || continue
        if [ -n "${LOA_NO_HOME:-}" ]; then
            echo "LoA: migration $id for $(basename "$home") will be marked skipped at the next Omarchy package change: $reason"
            continue
        fi
        install -m 644 -o "${owner%:*}" -g "${owner#*:}" /dev/null "$st/migrations/$id.sh"
        echo "LoA: skipped migration $id for $(basename "$home"): $reason"
    done
    for m in /usr/share/omarchy/migrations/*.sh; do
        [ -f "$m" ] && [ ! -e "$st/migrations/$(basename "$m")" ] || continue
        grep -qE 'qualcomm|qcom|limine|mkinitcpio|initcpio|boot-splash|boot-rebuild|modprobe|sshd|gpasswd|usermod|systemctl +(disable|mask)' "$m" &&
            echo "LoA: review pending migration $(basename "$m" .sh) ($(basename "$home")): $(grep -m1 '^echo' "$m" | cut -c7- | tr -d '"')"
    done
done

# Links left by the copied (pre-package) Omarchy tree shadow the packaged commands.
# Only reached with the package installed: the pacman hook fires on the omarchy
# package, and every image and update release since 2026-11-10 ships it. A root
# restored from a backup older than the package switch (2026-10-22) is not a
# supported state and needs the switch first (#128).
for f in /usr/local/bin/omarchy*; do
    [ -L "$f" ] || continue
    case $(readlink "$f") in /usr/share/omarchy/bin/*) rm -f "$f" ;; esac
done

python3 /usr/lib/loa/omarchy-menu-audit.py --apply || echo "LoA: WARNING: the menu audit failed"
exit 0
