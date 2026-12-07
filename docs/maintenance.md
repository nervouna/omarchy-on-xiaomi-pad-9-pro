# Maintenance

## Overlay workflow

- `rootfs-overlay/` = files the port **owns**. Edit here, preview with
  `tools/apply-overlay.sh --diff`, apply with `tools/apply-overlay.sh`. Every file it
  replaces is backed up first to `/var/backups/loa-overlay/<time>/`.
- `user-defaults/` = files the user may change: seeded by the first install (the image
  build, `LOA_FIRST_INSTALL=1`) only. An update (`tools/apply-overlay.sh`, `loa-update`)
  changes nothing under `/home`; it prints `differs from the default: <path>` for each
  file that is missing or differs from the installed copy.
- `/etc/hostname` is not in the overlay: the image build writes `shuntian` and an update
  never replaces it. Rename a tablet with `hostnamectl set-hostname NAME`.
- Never put a personal file (`~/.config/hypr/*.lua`, dotfiles) in `rootfs-overlay/`.
  Device Hyprland settings go in `/usr/share/loa/hypr/loa.lua`, which is loaded right after
  Omarchy's defaults and before the personal files, so the user always wins. An update
  does not edit `hyprland.lua` or any other file in the home directory.

## Updates (`omarchy update`)

Omarchy is installed from its own packages (`omarchy`, `omarchy-settings`) and
the tablet follows Omarchy's **aarch64 stable channel**: `[omarchy]`
(pkgs.omarchy.org) first, then Omarchy's Arch Linux ARM snapshot
(arm-stable-mirror.omarchy.org, about a day behind ALARM). Update the upstream
way: `omarchy update` (or the Update menu). It runs `pacman -Syu`, Omarchy's
migrations, the post-update hooks and `mise up`. Plain `pacman -Syu` is refused
by Omarchy's guard hook; `OMARCHY_ALLOW_DIRECT_PACMAN=1` overrides it. The image
ships no sync databases (a build's would be newer than Omarchy's snapshot and make
`pacman -S` fail with 404), and `tools/personalize.sh` ends with `pacman -Syy`.

What the tablet adds (all in `rootfs-overlay/`):

| Piece | Why |
|---|---|
| `IgnorePkg = aquamarine` + `/etc/pacman.d/hooks/10-loa-aquamarine-guard.hook` | Our Aquamarine is patched (below). When a new Hyprland needs a newer Aquamarine, pacman would install the stock one under `--noconfirm`; the guard aborts the whole transaction instead, with a message. Rebuild ours, install it with `LOA_AQUAMARINE=1 pacman -U ...`, update again |
| `/etc/pacman.d/hooks/95-loa-omarchy.hook` -> `/usr/lib/loa/omarchy-post-upgrade.sh` | After every Omarchy package change and every overlay install (`tools/apply-overlay.sh`, `loa-update`; there with `LOA_NO_HOME=1` unless it is the first install, so it writes nothing under `/home` and lists the skipped migrations still to mark instead): adds the `loa.lua` loader to `default/hypr/omarchy.lua`, re-applies `/usr/share/loa/omarchy/patches/*.patch` (a patch that stops applying is reported: check whether upstream fixed it), marks the migrations in `/usr/share/loa/omarchy/migrations-skip` as done, and lists pending migrations that touch boot, kernel modules, sshd or groups. Omarchy up to 4.5 detects this tablet as `aarch64-qualcomm` (a Snapdragon laptop), 4.6 as plain `aarch64` (it asks for UEFI, which this tablet does not have), so read those before they run |
| `/usr/lib/loa/omarchy-menu-audit.py` (run by the post-upgrade script and apply-overlay) + `/usr/share/loa/omarchy/menu-hide` | Omarchy's menu offers some installs ARM can't take (since 4.6 most x86-only entries carry Omarchy's own `omarchy-hw-x86` guard). The audit reads each Install entry and the scripts it calls, checks their packages with `pacman -Sp` (AUR fallbacks: the AUR's `arch`), and hides the entries that can't work by setting `when` to `false` (original kept in `loaWhen`, the reason in `loaHidden`). `menu-hide` adds what no package check sees (no kernel headers for DKMS). Hidden entries come back by themselves once their packages resolve. Run it without `--apply` for a report. It runs only when every repository in `pacman-conf --repo-list` has a sync database: otherwise it prints which ones lack it and writes nothing, neither hiding nor un-hiding (an image build's first run, before `setup-omarchy-repo.sh` replaces the stock `pacman.conf`, is skipped this way; a fresh image has no databases until `pacman -Syy`). An entry is hidden only for a missing package, an unsatisfiable dependency, an AUR fallback for other architectures only, or a `menu-hide` line; any other pacman failure leaves it visible |
| `/etc/pacman.d/hooks/30-loa-chrome-sandbox.hook` -> `/usr/lib/loa/chrome-sandbox.sh` | The kernel has no user namespaces, so Chromium and Electron apps need their `chrome-sandbox` setuid root and abort otherwise. Fixes any that a package installs without the bit, and hands a package tree owned by a stray uid to root |
| plymouth: drop-ins `/etc/systemd/system/plymouth-{halt,kexec,poweroff,reboot}.service.d/10-loa-off.conf` (`ConditionPathExists=!/usr/share/loa`), the other plymouth units masked (`/etc/systemd/system/plymouth-*.service` -> /dev/null) | `omarchy-settings` depends on plymouth; with no initramfs or LUKS here it would only take DRM master from the stage 1 splash and Hyprland at boot and shutdown. `omarchy-settings` 4.6 ships the four shutdown units as full overrides in `/etc`, and Omarchy's update moves an unowned file there away, so a `/dev/null` mask would vanish; a drop-in survives and also turns off plymouth's own unit in `/usr/lib` (4.5). `tools/overlay-install.sh` removes the old links for those four, and only a link to `/dev/null` |
| `/etc/pacman.d/hooks/90-omarchy-boot-splash.hook` -> /dev/null | Masks `omarchy`'s hook of the same name (pacman's way to disable a hook). It runs `omarchy-update-boot-splash` after an upgrade of sway, seatd, quickshell or libwlroots-0.20, which calls `mkinitcpio -P`; mkinitcpio is not installed, because the tablet boots without an initramfs |
| `/usr/lib/loa/setup-omarchy-repo.sh` + the wrapper `/usr/local/bin/omarchy-hook` | Omarchy 4.0.6's `omarchy-refresh-pacman` (Update > Channel, reinstall) copies its **x86_64** template on ARM (no `[alarm]`, `[multilib]`); the wrapper runs it for `pre-refresh-pacman` and puts back the aarch64 channel and `IgnorePkg` before it upgrades |

The post-upgrade script only notices a patch that stops applying. A patch whose
upstream fix leaves the patched lines alone keeps applying, so drop such a patch
by hand once its fix is installed: delete the file and add its path to the
"dropped patches" list in `tools/overlay-install.sh`, which takes the change out
of the installed Omarchy files again and removes the patch from the tablets.
`0006`, `0007` and `0008` went that way with Omarchy 4.5 (2026-11-11); `0005` and `0009` went that way with Omarchy 4.6.

A stable bump applies the new overlay before `omarchy update` (patches the new
release made unnecessary are kept until then, with a `kept` line) and once more
after it, which removes them.

Before a large update, tar the root to `/var/backups` (ext4: Omarchy's Snapper
snapshots don't exist here), as in "Backups" below without piping it off the
tablet. After it, reboot and check the desktop, touch, audio and Wi-Fi.

Mesa-KGSL (`/opt/omarchy-android/mesa`) is outside pacman. Its libraries must
still resolve after an update:
`LD_LIBRARY_PATH=/opt/omarchy-android/mesa/root/usr/lib ldd /opt/omarchy-android/mesa/root/usr/lib/libgallium-*.so | grep 'not found'`.
The builder now builds it without LLVM. The tablets' older build links
`libLLVM.so.22.1`; `/etc/pacman.d/hooks/20-loa-mesa-keep-llvm.hook` copies the
libLLVM it needs next to it before an llvm-libs upgrade removes it.

## Over-the-air updates (`loa-update`)

A tablet away from the Mac takes a new version of this repo's files over Wi-Fi.
Nothing runs on a timer: an update is installed only when the owner runs it.

```
sudo loa-update check             # installed version and the latest release's
sudo loa-update --diff            # download, verify, list what would change
sudo loa-update                   # download, verify, apply, record
sudo loa-update --tag <T>         # the bundle of release <T> (how a pre-release is tried)
sudo loa-update --file <PATH>     # a local bundle, <PATH>.sig beside it
sudo loa-update rollback          # undo the last applied update
sudo loa-update confirm           # keep an update now (it is kept by itself after 10 minutes on the desktop)
```

`releases/latest` never resolves to a pre-release, so a plain `loa-update` only
sees promoted releases. `--force` installs the same or an older version; an
unsigned or wrongly signed bundle is never installed.

**The bundle.** `tools/make-update-bundle.sh --version YYYYMMDD-N --out DIR
[--aquamarine PKG] [--key PRIVATE_KEY]` writes `DIR/loa-update.tar` (and with
`--key`, `DIR/loa-update.tar.sig`). It holds the committed `rootfs-overlay/`,
`user-defaults/` and `tools/overlay-install.sh` of `HEAD` (never the working
tree, so no git-ignored local input gets in), the patched Aquamarine package when
given, and `MANIFEST` (version, commit, sha256 of every member). Versions compare
as (date, N). The signature is `ssh-keygen -Y sign`, namespace `loa-update`; the
private key exists only as the secret `LOA_UPDATE_SIGNING_KEY` of the GitHub
environment `update-signing`, which only the branch `main` may deploy to; the
public one is `/usr/share/loa/update/allowed_signers`.

It does **not** hold Mesa-KGSL or `init_boot`: those stay wired and Fastboot-only.

**Cutting a release.** From `main`, by hand:

```
gh workflow run release-update.yml --ref main -f version=YYYYMMDD-N
```

or Actions > Release update > Run workflow on `main`. `N` is one more than the
highest N ever used that day, and **a version is never reused**, released or
withdrawn. Nobody pushes `update-*` tags by hand: the workflow creates the tag.
`.github/workflows/release-update.yml` runs two jobs, both only on `main`.
`build` (no secret) checks out the `main` commit the run started on and runs
`tools/check-update-tag.sh`: the version must be exactly `YYYYMMDD-N` and newer,
as (date, N) with N a number, than every existing `update-*` git tag **and**
every release (the union, so a withdrawn release whose tag was kept still blocks
its version). Then it builds the unsigned overlay-only bundle with
`tools/make-update-bundle.sh` and hands it on as an artifact. `release` is the
only job with the environment `update-signing`: it checks out no code and runs no
repository script. It re-validates the version, refuses when the tag
`update-<version>` already exists, checks the bundle's `MANIFEST` against the
version and the commit, signs the tar (`ssh-keygen -Y sign -n loa-update`, key in
a mode-600 file that an `always()` step removes), verifies the signature against
`allowed_signers` at that commit, and creates the tag and a **pre-release**
(`gh release create update-<version> ... --target <commit> --prerelease
--latest=false`) with `loa-update.tar` and `loa-update.tar.sig`. The release notes
hold the version, the commit, the sha256 of `loa-update.tar` and the canary
checklist. The test of the version gate is `tools/test-check-update-tag.sh`
(runs on macOS and Linux, and in the `lint` job). The Aquamarine package is not
bundled yet (#45); the workflow marks the place and the version rule it needs.

What stands between a commit and the signing key: the environment `update-signing`
admits only the branch `main` (Settings > Environments > update-signing >
Deployment branches and tags; GitHub enforces it whatever the workflow file on
another ref says), and `main` takes changes only through pull requests with the
`ci` check. The `if: github.ref == 'refs/heads/main'` on the jobs is a
convenience, not the gate.

**Canary, then promote.** `releases/latest` ignores a pre-release, so no tablet
gets it by itself. On the 8 GB tablet:

1. `sudo loa-update --tag <tag>` over Wi-Fi.
2. At once, before the reboot and before any `check` or `--diff` (they download again): `sha256sum /var/lib/loa-update/cache/loa-update.tar` equals the sha256 in the release notes.
3. Reboot; desktop, touch, audio and Wi-Fi work.
4. After 10 minutes on the desktop the marker is gone (`/var/lib/loa-update/pending` does not exist).
5. `sudo loa-update check --tag <tag>` passes (it verifies the release against its own installed `allowed_signers`, so a release that locks itself out fails here).

Then Actions > Promote update > Run workflow (on `main`) with the tag and that
sha256, or `gh workflow run promote-update.yml --ref main -f tag=<tag> -f sha256=<sha256>`.
`promote-update.yml` downloads the two assets, fails unless the tar's sha256
equals the input, the signature verifies against `main`'s `allowed_signers`, the
release is a pre-release and no newer version is already latest; then it clears
the pre-release flag and marks it latest. It uploads nothing, so the promoted
bytes are the tested bytes.

**Withdrawing a bad release.** `gh release edit <tag> --prerelease` (back to a
pre-release, if it was promoted) or `gh release delete <tag>` **without**
`--cleanup-tag`: the tag stays, so the version is never reused, and
`releases/latest` resolves to the previous release. A tablet that already
installed it goes back with `sudo loa-update rollback` while it is still within
its trial; otherwise ship a newer release (versions only go up).

**What `loa-update` does.** Before it writes anything: the signature over the
tar, no member that is absolute, contains `..` or is not a file, directory or
symlink, every member's sha256 against `MANIFEST`, and a version newer than the
installed one (a tablet with no recorded version, installed before this, counts
as older than any). Then it writes the update's record (the package of the
installed Aquamarine to go back to, the backup directory, the files it will
add), `last` and the marker `applying`, and syncs, before anything of the system
is replaced. Then it installs the bundled Aquamarine with
`LOA_AQUAMARINE=1 pacman -U`, but only when its version differs from the
installed one and the `libaquamarine.so` it provides is the one the installed
Hyprland depends on; otherwise the package is kept in
`/var/lib/loa-update/aquamarine/` and the output says why (install it by hand
together with the Hyprland that needs it, as under "Aquamarine" below). Then it
runs the bundle's own `overlay-install.sh apply` (the wired path, backups in
`/var/backups/loa-overlay/<time>/` included; each backup is synced before its
original is replaced) and records the version.

**Rollback.** `loa-update rollback` restores the files the update replaced from
its backup, removes the files and directories it added, reinstalls the previous
Aquamarine if it changed it, and restores the recorded version. It is one level
deep: the last applied update. Not undone: units newly enabled by the install
script, and its other steps (pacman channel, groups, icons).

If the Aquamarine install or the install script fails, `loa-update` rolls back
what it did at once and exits non-zero. An install that was killed in either
step (power loss, a closed terminal) is rolled back by the next boot, or by the
next `loa-update` before it installs anything. A rollback removes a stale
`/var/lib/pacman/db.lck` before it reinstalls Aquamarine, but only when no
pacman process runs.

**A rollback that cannot complete** (a file it cannot copy back, a failed
Aquamarine reinstall) exits non-zero and leaves the marker `applying`, the
record and the installed version as they are: it is retried by every boot check
and by the next `loa-update`, and `sudo loa-update rollback` retries it by hand.
`loa-boot-ok` never promotes it and `loa-update confirm` refuses it. `sudo
loa-update check` shows it as

```
loa-update: update state: the rollback of <version> (<trigger>) did not complete: <reason>
loa-update:   the next boot, sudo loa-update rollback, or sudo loa-update retries it; until then <version> is neither kept nor undone
```

**Automatic rollback.** The marker `/var/lib/loa-update/pending` follows the
update from the install to the confirmed boot:

| Marker | Written by | The boot check (`loa-update-rollback.service`) does | The 300 s deadline does |
|---|---|---|---|
| `applying` | `loa-update`, before the Aquamarine step and the install script; every rollback, before it changes anything | rolls back | rolls back and reboots |
| `applied` | `loa-update`, after the install script succeeded | nothing in the boot that installed it; in a later boot, sets `tried` | nothing |
| `tried` | the boot check | rolls back: the last boot never reached `loa-boot-ok` | rolls back and reboots |
| `booted` | `loa-boot-ok` (desktop up for 20 s), only from `tried` | rolls back: the last boot ended within its 10 minutes of trial | nothing |
| anything else (an empty or cut-off write) | | rolls back if `last` names a record, else removes it | nothing |
| (none) | `loa-update confirm` (only from `booted`), or a completed rollback | nothing | nothing |

The deadline acts only in a boot without `/run/loa-boot-ok`. It resets the
stage-1 boot counter only after a completed rollback, and reboots either way, so
a rollback that keeps failing in a boot without a desktop ends in Fastboot after
stage 1's three attempts instead of rebooting forever; a boot with a desktop is
never rebooted.

The boot check runs before the early LoA units (`loa-mdev`, `loa-modules`,
`loa-zram`, `loa-vendor-import`) and udev, through the copy of `loa-update`
kept with the update's record, so an update that breaks early boot or ships a
broken `loa-update` is still rolled back. It reloads systemd after a rollback.
The deadline unit runs through the same dispatcher.

Both waits below are uptime (`/proc/uptime`), which counts time in suspend: a
tablet that suspends (cover closed, idle on battery) acts at its first wake
after them.

- **300 s deadline.** `loa-update-deadline.service`: 300 s into a boot whose
  marker is `tried` or `applying` and that has not reached `loa-boot-ok` (no
  `/run/loa-boot-ok`), the tablet rolls the update back, resets the stage-1 boot
  counter if the rollback completed, and reboots by itself. If `loa-desktop` is
  active at that point it first waits up to 60 s more for `loa-boot-ok`, whose
  own 20 s wait does not advance while the tablet is asleep (a tablet that
  suspends right after the desktop came up wakes past the 300 s before
  `loa-boot-ok`); a desktop that is not active (failed, or between restarts)
  gets no wait. It never acts on any other marker, so a boot without a pending
  update is never rebooted.
- **10 minutes of trial.** `loa-update-confirm.service` runs
  `loa-update confirm` 10 minutes after `loa-boot-ok` if `loa-desktop` is still
  active; that deletes the marker and the update is kept. It waits for a
  `loa-update check` or `--diff` that is running at that moment (a download
  gives up when it stays below 1 kB/s for 60 s, or after 30 minutes, per try;
  three retries). `sudo loa-update
  confirm` does the same at once (only on `booted`). There is no confirm at
  shutdown: **a good update that is rebooted or powered off within its 10
  minutes is rolled back** by the next boot. Install it again (`sudo loa-update`, or
  `--file /var/lib/loa-update/cache/loa-update.tar` without a network) and let
  the desktop run 10 minutes.
- **Screen dark or touch dead after the reboot.** Hold Power until the tablet
  restarts, within the 10 minutes. **Placeholder, to be measured by the owner on
  the 8 GB tablet: how many seconds of holding Power force the restart, and that
  it boots Omarchy rather than Fastboot.** That boot finds `tried` or `booted`
  and rolls the update back. With systemd up but no desktop, the deadline does
  it after 300 s without a key press.

One update at a time: `loa-update` refuses a new update while the marker is
`applied`, `tried` or `booted` (also with `--force`), and says how to get out
(reboot and wait, `loa-update confirm`, or `loa-update rollback`). Do not run
`omarchy update` between an update and the boot that confirms it either: a
rollback would then undo the update on top of a changed system. `loa-update
check` shows the installed version, the marker and the last rollback (time,
version, and what triggered it: `manual`, `install-failed`, `applying`, `tried`,
`booted`, `deadline`) before it downloads anything, so a failed download still
shows them.

**State**, all in `/var/lib/loa-update/`: `version`, `pending` and
`pending-boot` (the boot id of the boot that installed the update), `last` (path
of the last update's record), `last-rollback`, `updates/<version>-<time>/` (its
backup directory, added files and directories, previous version, previous
Aquamarine package, install log, the `loa-update` that wrote it, and while a
rollback has not completed `rolling-back` and `rollback-error`; `.rolled-back`
once undone), `aquamarine/` (package files kept for rollback, rebuilt from the
installed files when no package file exists, and held-back bundled ones) and
`cache/` (the last download, kept until a newer one has fully arrived). A fresh
image records the bundle version it was built from (build date and `0`).

`builder/test-loa-update.sh` tests all this in the CI build, in a chroot of the
built root with a throwaway key.

## Kernel (`loa-kernel`)

The stock kernel has no user, PID or IPC namespaces, and they are built-in options:
no module adds them. The tablets run a kernel this repo builds instead: the public
Android common kernel the stock one was built from (branch `android16-6.12-2026-03`,
6.12.69; every project pinned in `kernel/manifest.xml`) with `kernel/loa.fragment`
(`USER_NS`, `PID_NS`, `POSIX_MQUEUE`, `IPC_NS`; also `FHANDLE`, which systemd expects, and
the netfilter `addrtype` match, which Docker's rules need; from `nitian2` on, AF_ALG
sockets (`CRYPTO_USER_API_HASH`, `_SKCIPHER`, `_AEAD`) with the three other options iwd
asks for and the stock configuration lacks (`KEY_DH_OPERATIONS`,
`PKCS8_PRIVATE_KEY_PARSER`, `CRYPTO_MD4`), and `DEVTMPFS` without `DEVTMPFS_MOUNT`:
nothing mounts it yet, `/dev` still comes from mdev). Its release is
`6.12.69-android16-6-<kernel/VERSION>-4k`, with `nitian1` as the first version
("against heaven", after the device's codename `shuntian`, "with heaven"). The kernel
the tablets are expected to run is the one the pin names, which can be older than
`kernel/VERSION`.

The kernel a version of this repo expects is named in
`rootfs-overlay/usr/share/loa/kernel/pin`: the release tag, the release string and the
sha256 of the two files that get installed. The root image and the update bundle carry
the pin, not the kernel. A tablet gets the kernel when its owner runs
`sudo loa-kernel update` (over the network) or `tools/install-kernel.sh` (over USB), and
the stock kernel stays one command away.

Omarchy still boots on the stock kernel now and then: the first boot of a fresh install,
the boot after a visit to Android, after `loa-kernel restore`. So everything in the
overlay works on both kernels, and the `no-userns.conf` drop-ins and the `chrome-sandbox`
hook stay.

**Why the stock modules still load.** The modules check a CRC per imported symbol
(`CONFIG_MODVERSIONS`, derived from DWARF type information), not the release string.
The rebuilt kernel exports the same CRC as the stock one for every symbol the tablet's
974 modules import (#57). Options that change a structure the modules see cannot be
added: `SYSVIPC` changes `task_struct` and with it every CRC, so `fakeroot` keeps needing
`fakeroot-tcp`; `CGROUP_PIDS` changes 4224 CRCs, so there is no `pids` cgroup controller.
nftables (`NF_TABLES` with the usual `NFT_*` options) changes 1412 CRCs, so there is none.
Try a new option as a pull request that edits `kernel/loa.fragment`: the `check` job says
whether it is safe.

**Build.** `.github/workflows/kernel.yml` (official Kleaf toolchain, about 35 minutes)
builds the tree twice, with the stock configuration (`baseline`) and with the fragment
(`loa`), and `kernel/compare-symvers.py` fails the run when a CRC of the baseline changed
or a symbol is gone. It runs on pull requests that touch `kernel/` or the workflow.
`kernel/prepare.sh` makes the two source changes: the release string, and
`EXPORT_SYMBOL_GPL` for `put_ipc_ns` and `init_ipc_ns`, which `rust_binder.ko` needs once
IPC namespaces are on (a gap in the Android common kernel). To publish a build:

```
gh workflow run kernel.yml --ref main -f release=true
```

creates the release `kernel-<release>` with `boot-gz.img`, the GKI modules
(`system_dlkm_staging_archive.tar.gz`), the configuration, the pinned manifest, the
source diff and `SHA256SUMS`. Then put its tag, release string and the two sha256 values
in the pin, in a pull request of its own. A new build gets a new `kernel/VERSION` (`nitian2`, ...): the
GKI modules are signed with a key made for each build, so a kernel only loads its own.

**Install.** On the tablet, with a network connection:

```
sudo loa-kernel update     # the pinned kernel, from its release
sudo loa-kernel restore    # the stock kernel again
sudo loa-kernel status
```

`update` downloads the two files to `/var/lib/loa/kernel/download` (a run that was cut
off resumes), checks each against the pin's sha256 and the release string inside the
image against the pin's, and writes nothing unless all three match. The pin came in the
signed update bundle (or the image), so the download itself needs no signature. It
refuses while a `loa-update` is on trial, so that a boot that fails has one cause.
`loa-update check` and `loa-update` print a line when the pinned kernel is not the
installed one; they never install it. Restart after it.

A new kernel reaches the tablets as an update whose bundle carries a new pin: try
`sudo loa-kernel update` on the 8 GB tablet during the canary, before promoting. Unlike a
`loa-update`, a kernel that does not boot is not rolled back by the tablet (see below).

With the tablet on USB instead:

```
tools/install-kernel.sh             # the kernel this checkout pins
tools/install-kernel.sh --restore   # the stock kernel again
```

It copies the slot's stock `boot` image to `backups/` on the Mac, then runs
`loa-kernel install` on the tablet. Either way, the install

- refuses unless the slot is marked successful and `boot` holds the stock kernel
  `6.12.69-android16-6-g586bfab1b9c5-abogki536749445-4k` (or a saved copy of it exists);
- keeps the stock image in `/var/lib/loa/kernel/boot_<slot>-stock.img`;
- builds `/usr/lib/modules/<new release>/`: hard links to the stock tree's `ramdisk/` and
  `vendor/` modules plus the rebuilt GKI modules. The stock tree is not touched;
- writes `boot_<slot>` and reads it back. Nothing else is written.

The boot image is put together on the tablet because `boot` is an AVB chain partition:
the unlocked bootloader accepts a digest mismatch, but refuses a `boot` whose vbmeta is
unsigned or whose footer is not at the end of the partition, and then stops in Fastboot
(`fastboot boot` fails as well while such an image is in flash). So the stock vbmeta and
footer stay in place and only the image in front of them is replaced, with the
gzip-compressed kernel: the uncompressed one does not fit.

`loa-kernel status` shows the running kernel, what `boot` holds and whether the stock
image is saved.

**If the tablet does not come up.** Hold Power + Volume Down for Fastboot, then
`fastboot flash boot_<slot> backups/boot-stock-<hash>.img` and `fastboot reboot`. This
needs a computer with `fastboot` and that file: away from the Mac, carry a copy
(`/var/lib/loa/kernel/boot_<slot>-stock.img` on the tablet is the same image). From a
running system: `sudo loa-kernel restore`. Both module trees stay, so either kernel
boots.

**Android.** Android's own GKI modules (`system_dlkm`) are signed for the stock kernel
and the rebuilt one does not trust them. `reboot-to-android` therefore writes the stock
kernel back first; on the next Omarchy boot `loa-kernel-reinstall.service` writes the
rebuilt kernel again, and the restart after that runs it. Holding Volume Up at power-on
starts Android on whatever kernel is in `boot`. On the rebuilt kernel Android does not
finish booting: 578 modules instead of 669 (no `bluetooth`, `rfkill`, `rust_binder`), and
`system_server` restarts about every 100 seconds. `adb` works and a restart returns to
Omarchy. Use `reboot-to-android`, or restore the stock kernel first.

**Reflashing the root image.** Restore the stock kernel before `tools/install.sh`, and
install the rebuilt one again afterwards. A fresh root that first boots on the rebuilt
kernel has neither the saved stock image nor the GKI modules: it comes up without them
(no Bluetooth, among others), `loa-kernel` cannot restore, and the stock image has to
come from `backups/` on the Mac through Fastboot.

**A new ROM.** `loa-kernel` only knows the stock kernel of OS4.0.5.0. After moving a
tablet to another ROM, restore the stock kernel first, and repeat the #57 comparison
against the new modules before building for it.

## Aquamarine (patched, `IgnorePkg = aquamarine`)

Hyprland runs on a patched Aquamarine. The base is Omarchy's own build, the one
Omarchy's Hyprland is built against: hyprwm's tag (`AQUAMARINE_TAG` in
`builder/pins.conf`) plus Omarchy's patch series, copied unchanged into
`patches/aquamarine-omarchy/` (source commit and order in its `series`).
`builder/in-builder.sh` applies them like Omarchy's PKGBUILD (`patch -Np1 --fuzz=0`),
then ours, `patches/aquamarine-0001-shuntian-*.patch`:
- a split primary plane (the SDE dual mixer underruns on one 3200-px pipe);
- DMA-heap scanout buffers for KGSL;
- a forced MODE_ID on modeset (first-frame DMS fix; without it there's no backlight/DPMS).

Omarchy's Hyprland uses what Omarchy's patches add (`IOutput::showsAdoptedPicture`, from
`aq-splash-adopt.patch`); on our build of the bare tag it crashed after the first
modeset (#146). So the build fails unless:
- the builder root's stock `aquamarine` is the Omarchy build in `AQUAMARINE_OMARCHY_BASE`;
- our library exports every strongly defined dynamic symbol of the stock one. Weak ones
  (template and inline instantiations, which a consumer defines itself) are exempt, and
  the log lists those ours lacks;
- it defines every symbol the image's Hyprland imports that the stock library defines,
  weak ones included (`builder/build-image.sh`, in the target root).

Like the stock package, ours is compiled with makepkg's flags (the builder root's
`/etc/makepkg.conf`). Their `-D_GLIBCXX_ASSERTIONS` makes the library define libstdc++'s
`std::string::_M_replace_cold`, which the stock one exports.

**Version.** Our pkgrel is Omarchy's followed by our own counter: `0.16.0-1.4.1` on
Omarchy's `0.16.0-1.4`. pacman sorts it above `1.4` and below every later pkgrel Omarchy
can publish (`1.5`, `2`, ...: makepkg allows one dot) and any later pkgver. So Omarchy's
Hyprland takes ours until one needs a newer Omarchy Aquamarine; pacman then wants the
stock package, and the guard hook stops the update. The build checks this ordering with
`vercmp`. The pkgrel `100` used before sorted above every Omarchy `1.x`, so Hyprland
0.57.2-12's `aquamarine>=0.16.0-1.2` accepted our ABI-older build and the guard never
fired. As `1.3.1` and later sort below `100`, pacman calls the first install over `0.16.0-100` a
downgrade; that is expected.

**Rebuild** whenever Omarchy's `aquamarine` pkgver or pkgrel changes, not only on a new
hyprwm tag (the build fails until then, and a Hyprland that needs it stops at the guard):
1. copy the new PKGBUILD's patches into `patches/aquamarine-omarchy/`, and its order and
   commit into `series`;
2. in `builder/pins.conf`, set `AQUAMARINE_TAG`, `AQUAMARINE_OMARCHY_BASE`, and
   `AQUAMARINE_PKGREL` to the new base pkgrel followed by `.1` (a change to our patch
   alone bumps only the counter);
3. rebase our patch if it no longer applies;
4. take the package from the `ci` run's `aquamarine-pkg` artifact (or the output directory
   of `builder/build-image.sh`) and install it with
   `sudo LOA_AQUAMARINE=1 pacman -U aquamarine-*.pkg.tar.zst`, together with the Hyprland
   that needs it.

Keep backups of the old `.so` **outside** `/usr/lib` (ldconfig picks up stray
`libaquamarine.so.*`).

## Packages the overlay expects

Installed by hand (the overlay doesn't install packages): `zram-generator` (masked, kept
for reference), `earlyoom`, `archlinuxarm-keyring`, `btop` (both in Omarchy's base list
but missing here), and from the AUR `fakeroot-tcp` (the kernel has no SysV IPC, so stock
`fakeroot` can't work; it has to be bootstrapped once without fakeroot; it provides
`fakeroot`, which the `omarchy` package depends on) and `yay-bin`.
The pacman channel (`[omarchy]` first, Omarchy's ALARM snapshot) is set by
`/usr/lib/loa/setup-omarchy-repo.sh` (apply-overlay, personalize). (`xorg-xrdb` + `libxmu` got installed for a reverted Xft.dpi preset; harmless.)
The golden image already contains them; check with `pacman -Q` after other installs.

## Things outside pacman

| What | How it's updated |
|---|---|
| Mesa-KGSL (`/opt/omarchy-android/mesa`) | `builder/build-image.sh` builds it; copy `out/mesa` over the tree (see "Updates" for the library check) |
| Aquamarine | our package, see above |
| mise | GitHub binary to `/usr/local/bin/mise` (check SHASUMS256) |
| Coding agents | `mise up` (alias `mup`), never their self-updaters |

## Root image from CI

`.github/workflows/build-image.yml` builds the from-scratch root image
(`builder/build-image.sh`, runbook 1A) on a GitHub-hosted `ubuntu-24.04-arm`
runner: it unpacks the signature-checked Arch Linux ARM tarball, enters it with
`chroot` and runs the builder there as root. It runs on every push to `main`, on
pull requests that touch `builder/`, `rootfs-overlay/`, `patches/`,
`user-defaults/`, `tools/overlay-install.sh` or the workflow, and on demand
(Actions > Build image > Run workflow). Two more jobs run on every push and pull
request: `check-public` (`tools/check-public.sh`) and `lint` (`tools/lint.sh`:
shell and Python syntax, shellcheck at error level).

The tarball's signature is checked against the fingerprint pinned in the
workflow (`ALARM_KEY_FPR`). The public key itself is read from
`builder/archlinuxarm-keyring.gpg`, a copy of `archlinuxarm.gpg` from
github.com/archlinuxarm/archlinuxarm-keyring, so the job does not depend on a
keyserver. The bootstrap's `apt-get` and `pacman` downloads retry up to five
times, because runner networking drops out now and then.

The `ci` job passes when every other job passed or was skipped. It is the one
check that `main`'s branch protection requires, so pull requests land with
`gh pr merge --auto --squash` once it is green; direct pushes to `main` are
rejected.

The job checks the image (`sha256sum -c`, a full decompression, a 16 GiB size, `e2fsck -fn`
on the decompressed file) and uploads the artifact `omarchy-scratch-image` for
14 days: `omarchy-scratch-DATE.img.zst` and its `.sha256`. To get it:

```
gh run list --workflow build-image.yml --status success --limit 1
gh run download <run-id> -n omarchy-scratch-image -D /tmp/omarchy-image
(cd /tmp/omarchy-image && shasum -a 256 -c *.sha256)
```

The image has no SSH key, Android property snapshot or `images/pkgs` extras
(local-only inputs): add the key with `tools/apply-overlay.sh` after the first
boot, or build locally for an image that has them.

The job fails when the build log reports an Omarchy patch that no longer
applies (`LoA: WARNING: <patch> no longer applies`), except the patches listed
in `EXPECTED_STALE_PATCHES` at the top of the workflow (empty now). When an
Omarchy update breaks a patch, fix or drop the patch; list it there only while
the tablets still need it on an older Omarchy.

## Backups

Full root backup to the Mac (the live system is fine; sockets are skipped):

```
tools/tssh 'tar --one-file-system --xattrs --acls --numeric-owner -cpf - -C / . | zstd -T8 -3 -q' > ~/LoA-backups/omarchy-root-$(date +%F).tar.zst
```

Keep backups out of this repository: they hold secrets.

## Memory

- 7.3 GiB usable on the 8 GB model.
- zram (`loa-zram.service`, zstd, sized to RAM; zram-generator is masked because systemd sees no udev device events here) and earlyoom
  (`/etc/default/earlyoom`) are the safety net. systemd-oomd can't work here:
  the bootloader sets `cgroup_disable=pressure`.
- zram swappiness 150 lives in `/etc/sysctl.d/zzz-loa-zram.conf`, which sorts after
  Omarchy's sysctl files (`99-omarchy-sysctl.conf`, swappiness 1 since 4.6, and
  `zz-omarchy-low-memory.conf`, 100).
- The journal is capped at 500 MB, because the keyboard driver logs every touchpad packet.

## CPU frequency

- The stock kernel command line sets `cpufreq.default_governor=performance`, and Android's
  post-boot script, which would switch to `walt`, does not run here. `loa-cpufreq.service`
  (`/usr/lib/loa/cpufreq-setup.sh`) sets `schedutil` on both policies once the cpufreq
  driver's module is loaded.
- Measured on the 8 GB tablet ([#60](https://github.com/nervouna/omarchy-on-xiaomi-pad-9-pro/issues/60)):
  0.6 W less than `performance` when idle, screen on or off; same sustained throughput;
  short bursts take 1.6 times as long. `walt` draws 0.14 W less than `schedutil` at its
  boot defaults with the screen off, but a short burst takes about three times as long
  without Android's input boost.
- To try another governor: `GOVERNOR=walt` in `/etc/default/loa-cpufreq`, then
  `systemctl restart loa-cpufreq`. The setting is runtime only; nothing is written to the boot image.
- The same service stops most of the idle frequency switching, which is what `schedutil`
  at its boot defaults pays over `walt`. Kernel RT threads carry `uclamp.min` 1024
  (`/proc/sys/kernel/sched_util_clamp_min_rt_default`), so each wake-up takes `policy0`
  from its lowest step to its highest, and `rate_limit_us` 45 lets `policy6` switch about
  20 times a second. The service writes 0 into the RT clamp (Android's post-boot script
  does the same) and then 10000 into `schedutil/rate_limit_us` on both policies.
- Measured on the 8 GB tablet ([#60](https://github.com/nervouna/omarchy-on-xiaomi-pad-9-pro/issues/60)):
  0.09 W less awake with the screen off (0.81 W to 0.72 W, the same as `walt`), 0.15 W
  less with a static screen on; ramp-up, burst latency and throughput unchanged. Neither
  setting works alone: the clamp alone changes nothing, and the rate limit alone draws
  more (0.91 W to 0.96 W), so the rate limit is written only after the clamp is accepted.
  Not measured: the latency of RT threads themselves (audio, touch and pen interrupt threads).
- To go back to the boot state: `RT_CLAMP_MIN=1024` and `RATE_LIMIT_US=45` in
  `/etc/default/loa-cpufreq`, then `systemctl restart loa-cpufreq`.
- The same service lowers the bus clock floor. The vendor bus DCVS driver starts
  `/sys/devices/system/cpu/bus_dcvs/{DDR,LLCC,DDRQOS}` with `boost_freq` at `hw_max_freq`
  "for better boot perf", and Android's post-boot script, which writes `hw_min_freq` into
  it, does not run here, so the memory and cache clocks stay at maximum. The service
  writes `hw_min_freq` into each `boost_freq`.
- Measured on the 8 GB tablet ([#60](https://github.com/nervouna/omarchy-on-xiaomi-pad-9-pro/issues/60)):
  0.24 W less (1.11 W to 0.87 W, 22 %) awake with the screen off; no change while the
  screensaver runs, since the clock is at maximum anyway; same sustained memory
  throughput. The cost: a short memory-heavy burst after a pause takes about 1.6 times as
  long (a 64 MiB copy: about 9 ms to 14 ms).
- To go back to the boot state: `BUS_FLOOR=max` in `/etc/default/loa-cpufreq`, then
  `systemctl restart loa-cpufreq`. A missing `bus_dcvs` directory or a refused write is
  logged but does not fail the unit.

## Idle

- hypridle (`~/.config/hypr/hypridle.conf`, a user default) is the only timer; its steps
  are in `/usr/lib/loa/idle.sh`, which reads the power source
  (`/sys/class/power_supply/usb/online`) when a step fires.
- On battery: after 1 min the backlight fades to 1 % (`loa-autobrightness` does it while
  `/run/user/1000/loa-idle-dim` exists, and writes the earlier value back without
  learning a bias), after 2 min the screen switches off and `loa-sleepd` suspends. The
  screensaver never starts, because the screen is off before Omarchy's 150 s
  (`idle.screensaver` in `~/.config/omarchy/shell.json`): keep the second timeout below
  that value. Patch 0005 is gone: from Omarchy 4.6 the native screensaver no longer
  relights a display that is off (upstream's finding, checked on the tablet under #98).
- On external power: Omarchy's screensaver at 150 s, screen off 5 min after that
  launch (it counts as activity), so 7.5 min after the last input.
- The power key and the cover wake the screen without hypridle seeing input, so
  `loa-autobrightness` also ends the dim whenever the panel comes back on.
- Double tap to wake: `loa-power-key` arms the touch controller's double-tap gesture
  (`loa-xtouch set 14 1`, read by the driver when the panel goes off) and disarms it
  while the cover is closed. The gesture arrives as `KEY_WAKEUP` on
  `NVTCapacitiveTouchScreen` and also wakes s2idle. After an idle screen-off Hyprland
  takes the key itself (`key_press_enables_dpms`); after a power-key screen-off the
  touchscreen is disabled in Hyprland, so `loa-power-key` reads the key. A single tap
  does nothing.
- To test the battery steps on the USB cable: `touch /run/user/1000/loa-idle-on-battery`.
- An installed `hypridle.conf` is never replaced by an update: `tools/overlay-install.sh`
  lists it as `differs from the default`, and the owner copies the new default over it
  (it applies from the next boot).

## Power baseline (`tools/powertest`)

One command on the Mac measures the 8 GB tablet on battery with the USB cable
attached and nobody at the tablet
([#93](https://github.com/nervouna/omarchy-on-xiaomi-pad-9-pro/issues/93)):

```
tools/powertest/powertest.py setup      # once, and after a change to the test project
tools/powertest/powertest.py run        # 3 workloads x 3 repeats x 10 min
tools/powertest/powertest.py report DIR # rebuild report.md from a run's directory
```

The report goes to `~/.local/state/loa-powertest/<run id>/report.md` (`--out DIR`
to change it), with `report.json` and each block's `loa-powerlog` file beside it.
Durations, repeats, order and the charge window are options (`run --help`); for a
quick check, `--repeats 1 --seconds 120 --window 0-100`. From a worktree, which has
no `keys/`, set `TSSH=<main checkout>/tools/tssh`. The script runs on the system
Python (`/usr/bin/python3`): macOS hides the interfaces' MAC addresses from
Homebrew's Python and its children, so `tools/tssh` cannot find the tablet from there.

**Cutting the charger input.** `/sys/devices/platform/soc/soc:mca_charge_interface/input_suspend`
takes a vote, `<client> <type> <0|1>`: `<client>` is any name, `<type>` is `buck`
or `all`; a bare `1` fails with `EINVAL`. Reading the file lists the votes
(`buck eff_client:<client> 1`), and the input stays cut while any client votes 1,
so resume with the same client name (the test uses `loa-powertest`).
`suspend_status` (0/1) is the reliable flag; `battery/status` keeps saying
`Charging` and `usb/online` stays 1 while the input is cut. While cut,
`usb/current_now` reads 0, the USB data link and SSH stay up, and system power is
battery voltage times battery current (`battery/current_now` is positive when
discharging). A reboot clears every vote (checked: cut before `systemctl reboot`,
`suspend_status` 0 and 1.1 A input 37 s after boot). A cable replug was not checked.

**Which number tuning is compared on**
([#95](https://github.com/nervouna/omarchy-on-xiaomi-pad-9-pro/issues/95),
[#134](https://github.com/nervouna/omarchy-on-xiaomi-pad-9-pro/issues/134)): the
`agent-session` workload, run at night (00:00 to 08:00), is the primary number; it
is the default of `--workloads` and the report leads with it. `agent` is kept for
comparison with runs before 2026-11-28. The night run of 2026-11-28 (`20261128-001128`,
3 repeats) gave `agent` 5.67 W (SD across repeats 0.042 W), `agent-session` 5.43 W
(SD 0.013 W) and `idle` 4.65 W (SD 0.015 W), with the same work per block;
`replay+build@4` drew 5.30 W. The options of
[#60](https://github.com/nervouna/omarchy-on-xiaomi-pad-9-pro/issues/60) are
compared on `agent-session`. In daytime, compare on the default `replay`, which
was chosen to draw about what the agent draws (candidates below). A run in daytime
is `--workloads replay,idle`; the agent blocks would be skipped anyway.

**Workloads** (all have the same services running: the Vite dev server of
the fixed project in `tools/powertest/project`, a test Chromium on its page and a
terminal, all under `/opt/loa-powertest`, nothing in the user's home):

- `agent` (kept for comparison with runs before 2026-11-28): Pi Agent with `tools/powertest/prompt.txt` against
  the LAN endpoint, temperature 0, looped with a project reset until the block
  ends. The endpoint gets one warm-up request before every agent block (its first
  answer after 5 idle minutes takes about 17 s). A failed warm-up, a 503 or any
  other endpoint error makes the repeat invalid; an invalid repeat of any workload
  is run again, up to 3 attempts in all (`--max-attempts`). **The endpoint may be used only from 00:00 to 08:00
  Mac local time**: outside that window, or when a block would end after 08:00,
  the agent blocks are skipped with a line in the report (`--agent-anytime` is for
  a person at the keyboard only). The endpoint's address, model and key are in
  `/root/.config/loa-powertest/llm.env` on the tablet (mode 600) and nowhere else;
  Pi's `models.json` is written to `/run/loa-powertest/pi-agent` for the block and
  removed after it. No output of Pi leaves the tablet, only counts.
- `agent-session` (the primary number): the same tasks, warm-up and rules as `agent`, but one Pi
  process in its RPC mode stays up for the whole block and gets the prompt again
  after each project reset, in a new conversation (`new_session`, so the context
  stays that of one task); the report counts its Pi process starts (1) beside
  `agent`'s, which starts one Pi per task
  ([#123](https://github.com/nervouna/omarchy-on-xiaomi-pad-9-pro/issues/123)).
- `replay` (the daytime stand-in; default `replay+build@4`): every `--period`
  seconds (default 4) the next edit of
  `tools/powertest/edits.json` (forward through the list, then back), wait until the
  page shows it, reload the page, check again, then the `--replay-step` (default
  `build`):
  `build` is a production `vite build` into `/run/loa-powertest/work/dist`
  (outside the project, so the dev server does not react to it), `test` is
  `node --test` on `tools/powertest/tablet/project.test.mjs` (checks that hold in
  every state the edits put the project in). A step that exits non-zero fails its
  cycle; a repeat with a failed cycle is invalid. No model in the loop. A variant is
  named in `--workloads` as `replay[+STEP][@PERIOD]`, for example `replay+build@4`,
  so variants can be interleaved in one run; plain `replay` takes the defaults.
- `idle`: nothing else running. Separates backlight and base draw from compute.

**Replay candidates** ([#96](https://github.com/nervouna/omarchy-on-xiaomi-pad-9-pro/issues/96),
2026-11-16, image `20261116-1`, kernel `nitian1`, same fixed conditions as the first
baseline). Target: within 0.3 W of the agent's 5.64 W (SD 0.061 W) with an SD across
repeats of at most 0.1 W. The old replay (30 s, no step) drew 4.70 W. 3 repeats of
10 minutes each, start window 85-90 %:

| Candidate | Mean | SD across repeats | Blocks | Agent minus candidate |
|---|---|---|---|---|
| `replay+build@4` (a `vite build` per cycle) | 5.30 W | 0.064 W | 5.27 5.26 5.37 | +0.34 W |
| `replay+test@4` (`node --test` per cycle) | 5.20 W | 0.057 W | 5.26 5.18 5.16 | +0.44 W |
| `replay@4` (shorter period, no step) | 5.17 W | 0.080 W | 5.14 5.12 5.27 | +0.47 W |
| `replay+build@3` | 5.55 W | 0.110 W | 5.50 5.68 5.47 | +0.09 W |
| `idle`, same session as the first three | 4.61 W | 0.018 W | 4.63 4.62 4.60 | |

The first three ran interleaved in one run; `replay+build@3` was added after their
first repeats fell short and ran in a second run straight after. A production build
of this project takes about 150 ms and the test run about 100 ms, so the steps add
little (0.03 to 0.13 W over `replay@4`); the edit cycle itself (a hot update, a
page reload and Chromium repainting the page) is most of the cost, and it rises
faster than linearly as the period shortens. No candidate meets both targets:
`replay+build@3` is 0.09 W from the agent but its SD is 0.110 W; of those with an SD
within 0.1 W, `replay+build@4` comes closest and is the default, 0.34 W short of
the agent. So the daytime replay ranks tuning options by a load about 0.7 W over
idle, not quite the agent's 1.0 W. Today's idle (4.61 W) matches the first
baseline's 4.62 W, so the once-a-minute digest sampler costs nothing measurable.

**Charge window** (#96): idle measured in the default 85-90 % window gave 4.615 W
(SD 0.018 W, 3 blocks, all started at 88 %); idle with `--window 70-90` gave 4.621 W
(SD 0.019 W, 7 blocks started at 84, 80, 77, 73, 72, 70 and 73 %). The difference,
0.006 W, is below the SD, so the default window is now 70-90 %: blocks run back to
back while the charge stays in it, and the runner charges only below 70 % (to 73 %).

**Fixed conditions** (recorded in each report): backlight at a fixed raw value
(`--backlight`, default 820 of 4095) with `loa-autobrightness` paused
(`/run/loa-autobrightness-off`); hypridle held off by a systemd idle inhibitor
(it honours one, checked with a test listener; the inhibitor ends with its
process); Omarchy's screensaver timer off (`omarchy-toggle-idle stay-awake`,
put back only if it was off before); each block starts between 70 and 90 %
charge (`--window`): the runner drains with the input cut, or charges to the window's
low end plus 3 % (`--charge-margin`) with the screen
on at backlight 40 and the services stopped (not with the screen off: then the
Mac loses the USB link for minutes,
[#72](https://github.com/nervouna/omarchy-on-xiaomi-pad-9-pro/issues/72));
kernel, governor and tunables, bus floor, `sleep_disabled`, image, package
versions, memory and swap at the start and end of each block, battery and CPU
temperature, and a hash of the Wi-Fi network's name. Each block: services
started fresh, 30 s settle, input cut and checked (`suspend_status` 1, USB
current 0), `loa-powerlog` every 10 s with 1 s samples, the first 20 s
discarded, input resumed and checked. A block is invalid when the USB current
was not 0 or the battery did not discharge in every record, the tablet slept,
the screen went off, the screensaver started or the backlight changed, or its
workload failed. The report also counts the records in which `usb0` moved any
bytes: a block with the USB link down for part of it is still measured.

**USB link drops.** The link to the Mac drops now and then for seconds to minutes
(#72), also with the charger input cut and the screen on (seen in three of nine
development blocks on 2026-11-16, 35 s to 5.5 minutes each). So the tablet runs each
block by itself: `block start` also starts a unit that ends the block and resumes
the input after its time, and the runner collects the result when the link is
back. During a block the runner makes no SSH logins. A run whose tablet side was
restored meanwhile (watchdog) waits for the tablet, starts again and repeats the
block.

**Safety.** The runner holds `/run/loa-powertest/active` on the tablet for the
run and refuses to start while `/var/lib/loa-update/pending` or `/loa/dev-watchdog`
exists (a boot that reaches `loa-boot-ok` disarms the dev watchdog and removes that
file). Everything is restored by `loa-powertest.py end` (input, backlight,
auto-brightness, inhibitor, screensaver timer, test processes, lock). It also
runs on its own: when the runner dies (it keeps an SSH session open whose end of
file the tablet reads; after 20 s without a successor session the tablet
restores: checked with `kill -9` on the runner 60 s into a block, charging again
after 21 s, everything restored after 26 s), and from a watchdog unit when no
heartbeat came for 900 s (the Mac or the link is gone for good), when the run
overruns, or below 30 % charge with the input cut. Every cut also ends on the
tablet: at the end of its block (plus a 120 s backstop) or, for a drain, at its
charge target. `/var/log/loa-powertest/restore.log` records each restore.
`tools/powertest/tablet/loa-powertest.py end` by hand restores a tablet left in
any state.

## Wi-Fi driver ini (`WCNSS_qcom_cfg.ini`)

`/usr/lib/firmware/wlan/qca_cld/wcn7750/WCNSS_qcom_cfg.ini` is the vendor's file
(copied from the vendor partition by `setup-wlan-files.sh` and `import-vendor.sh`)
plus one block of this port's keys between `# loa: begin port keys` and
`# loa: end port keys`, above the file's `END` line (the driver reads nothing after
it). `/usr/lib/loa/wlan-ini-keys.sh <file>` writes the block; both install paths call
it, and `setup-wlan-files.sh` runs on every overlay update, so an existing install
gets the block too. It is idempotent: the block is rewritten in place, a vendor line
that sets one of the keys is commented out with `#loa: ` (the port's value wins,
once), and the file is only replaced when it changes. To change the keys, edit
`KEYS` in that script.

| Key | What it silences |
|---|---|
| `gMulticastHostFwMsgs=0` | app id 27 (firmware diagnostics, twice a second from a kworker) and app id 17 (service messages, about twice a minute) |
| `wlanLoggingEnable=0` | app id 28 (host logging, the `wlan_logging_thread`) |

Either key alone leaves the other's ids failing, at a higher rate than before
(measured: `gMulticastHostFwMsgs=0` alone, 165 app id 28 lines in 5 minutes;
without it, 64 app id 17 lines). `gEnablefwlog=0` is not needed. With both, a boot
logs about 3 lines in its first 10 minutes (app ids 17 and 26, around Wi-Fi
connect), against about 650 to 1200 without.

Background ([#103](https://github.com/nervouna/omarchy-on-xiaomi-pad-9-pro/issues/103)):
the driver multicasts its diagnostics on the `cld80211` generic-netlink family for
Android's `cnss_diag`. Nobody listens here, so every send fails with an err-level
`nl_srv_bcast: send msg to cld80211 fails for app id N` kernel line, about once a
second without these keys. Never put `gEnableWoW` in the block: the WPSS firmware
crashes (engineering log).

## Usage digest

One summary a day of what the tablet did, for the weekly planning run
([#30](https://github.com/nervouna/omarchy-on-xiaomi-pad-9-pro/issues/30)):

- `loa-digest.timer` (daily at 00:10, `Persistent=true`) runs
  `/usr/lib/loa/loa-digest.py` for the last 24 h and writes
  `/var/lib/loa-digest/<date>.json` and a short `<date>.txt`; `<date>` is the day the
  period ends in. On demand: `python3 /usr/lib/loa/loa-digest.py --since 2026-11-10
  --until 2026-11-11` (local time; `@epoch` also works).
- `loa-digest-sample.timer` runs the same script with `--sample` once a minute while
  the tablet is awake (no `WakeSystem=`): one JSON line of about 130 bytes to
  `samples/<date>.jsonl` (about 190 KB for a day awake, about 26 KB once the next
  digest has gzipped it). It holds what the journal does not: charge counter, battery and USB
  current and voltage, screen (DPMS of `card0-DSI-1`), the hottest `cpu-*` zone
  (not `cpu-hw-trip-*`, which reads the trip threshold), `quiet_therm`, cooling
  devices above state 0 (not `panel0-backlight`, whose state is its brightness
  level), and the time asleep since boot (`CLOCK_BOOTTIME` minus `CLOCK_MONOTONIC`).
- Sections: `versions` (as installed when the digest runs, plus the boots in the
  period), `battery` (drain in %/h from the charge counter, split into
  screen on, screen off awake and s2idle; a split under 15 minutes is null with the
  reason; the sign of the battery current is taken from the charge counter, else the
  documented one), `thermals`, `suspend` (from loa-sleepd's journal lines; time asleep
  from the step of real-time minus monotonic time at each `resumed:` line; a suspend that began before the period counts only the part inside it), `errors`
  (kernel messages at err and above plus failed-unit messages, numbers and addresses
  masked, top 30; the keyboard driver's touchpad packet lines are dropped) and
  `crashes` (coredumps by executable name, failed units, Hyprland restarts). A section
  whose source is missing is `null`, with the reason under `reasons`. Without samples
  (days before the sampler ran) `battery` and `thermals` are null.
- Retention: digests and samples older than 35 days are deleted by the digest run.
- On the Mac: `tools/fetch-digests.sh` copies new or changed (by SHA-256) digests from the tablet on the
  cable into `${XDG_STATE_HOME:-~/.local/state}/loa-digest/<hostname>-<RAM>g/`
  (nominal RAM; today `shuntian-8g` and `tian-12g`, the 12 GB tablet was renamed) and
  prints the newest digest's date and age per tablet; with no tablet reachable it says so
  and still exits 0. Pull only: the tablet holds no destination or credential.
- Left out on purpose: window titles, command lines, file names under `/home`, URLs,
  SSIDs, MAC and IP addresses, serial numbers, typed text, boot and machine IDs. Every
  journal string goes through one filter before it is written (`scrub()`, tested in
  `tools/test_loa_digest.py`). Process and unit names stay. The digest never reads
  `/sys/kernel/debug/qcom_cpuss_sleep_stats` (a read hung a core, #60).
- Installed by an overlay update; the timers start at the next boot, or at once with
  `systemctl start loa-digest.timer loa-digest-sample.timer`.

## Prebuilt helper binaries

Ten ELF binaries are tracked in git. `tools/check-helpers.sh` (the `helpers`
job of `.github/workflows/build-image.yml`, part of the `ci` check) fails when
a tracked ELF file is missing from this table or its sha256 differs, when
busybox differs from the Ubuntu package binary (only warns when no mirror has
the package any more), and, on a pull request, when a
source and the binary built from it do not change together. The sha256 column is
the file as committed.

| Binary | Source | Toolchain | Build command | sha256 |
|---|---|---|---|---|
| `boot/busybox-static` | Ubuntu `busybox-static` 1:1.36.1-6ubuntu3.1 (arm64), BusyBox 1.36.1, unmodified | Ubuntu's own build | extract `usr/bin/busybox` from `http://ports.ubuntu.com/ubuntu-ports/pool/main/b/busybox/busybox-static_1.36.1-6ubuntu3.1_arm64.deb` (deb sha256 `d96535e0402c011e0ee43449799df2f4504d44b842e4f2b3a6cbc845508eaafc`); once the version is superseded the mirrors drop it: the package page is `https://launchpad.net/ubuntu/+source/busybox/1:1.36.1-6ubuntu3.1` (a direct download from there was not established) | `52151e7f322f926b64049cdaa1410dc3ea6485525e0624b05813791c219ae933` |
| `rootfs-overlay/usr/lib/loa/busybox` | same file as `boot/busybox-static` | same | same | `52151e7f322f926b64049cdaa1410dc3ea6485525e0624b05813791c219ae933` |
| `boot/initramfs/loa/loa-helper` | `boot/loa-helper.c` | Homebrew zig 0.17.1 on macOS (2026-11-29, #118) | `zig cc -target aarch64-linux-musl -O2 -static -s` (the `loa-helper` line of `tools/build.sh c`) | `fd0b9c6b95691c7ac17ed7ddf5b693d4c009bef5e30f651d124c686538e9a5b6` |
| `rootfs-overlay/usr/lib/loa/loa-helper` | `boot/loa-helper.c`; a copy of the boot one, as `tools/build.sh` makes it | same | same | `fd0b9c6b95691c7ac17ed7ddf5b693d4c009bef5e30f651d124c686538e9a5b6` |
| `rootfs-overlay/usr/lib/loa/loa-splash-off` | `tools/src/splash-off/loa-splash-off.c` | same | `tools/build.sh c` | `badc53289d6d6885e85eff67fc78612b5ec4b956e3dd677f017adc820f07c3c8` |
| `rootfs-overlay/usr/lib/loa/loa-xtouch` | `tools/src/xtouch/loa-xtouch.c` | same | `tools/build.sh c` | `c369465289589f3d209e278d47aa516ff609eb292f514b1e743626956a64dc9b` |
| `rootfs-overlay/usr/lib/loa/loa-thp-launcher` | `tools/src/thp-launcher/loa-thp-launcher.c` | Android NDK clang 22.0.1 (`.comment`; based on r584948b), LLD 21.1.8, links Bionic `libdl`/`libc`; the NDK release and API level are not recorded | not in `tools/build.sh`; command not recorded (`aarch64-linux-androidNN-clang -O2 ... -ldl`) | `c0f6e000e5f5684649fc96cf57d76ba15a02458df6746d03bac8bca938efb9ac` |
| `rootfs-overlay/opt/loa-android/loa/lib64/libloa_selinux_stub.so` | `tools/src/selinux-stub/libloa_selinux_stub.c` | Homebrew clang 21.1.8 and Homebrew LLD 21.1.8 (`.comment`), not the NDK that `tools/build.sh` names | `tools/build.sh ndk` line `aarch64-linux-android31-clang -O2 -fPIC -shared -nostdlib`, then `llvm-strip --strip-debug` | `2923d66035ab5a26d7c360c998758c20fd2c46f94dd27cc8c67313dd77ec8348` |
| `rootfs-overlay/opt/loa-android/loa/bin/loa-bthci` | `tools/src/loa-bthci/loa-bthci.cpp` | Android NDK r28c (clang 19.0.1); links the tablet's `libbinder_ndk.so` | `tools/fetch-device-libs.sh`, then `tools/build.sh ndk` (`aarch64-linux-android31-clang++ -O2 -std=c++17 -static-libstdc++ ... -lbinder_ndk`) | `50420143585db418e4739a635d9ad4e2bbf8ba0616a13469428663647fe26f56` |
| `rootfs-overlay/opt/loa-android/loa/bin/loa-pal` | `tools/src/loa-pal/loa-pal.cpp` | Android NDK r28c (clang 19.0.1); links the tablet's `libpalclient.so`, headers from CodeLinaro arpal-lx tag `lnx.2.0.r10-rel` | `tools/fetch-device-libs.sh`, then `tools/build.sh ndk` (`aarch64-linux-android35-clang++ -std=c++17 -O2 ... -lpalclient -Wl,--allow-shlib-undefined -static-libstdc++`) | `75b79baca4a4e217fffde0b3ea66a517ebcd3304df4d2c1d6fc606b7f9bc641b` |

Why only busybox is checked by content: a rebuild on a GitHub runner did not
reproduce any of the C helpers bit for bit. With official zig 0.14.1, 0.15.1,
0.15.2, 0.16.0, 0.17.0 and 0.17.1 (aarch64 Linux tarballs, the flags above) no
output matched, and the tracked files differ in layout, not only in metadata:
`boot/initramfs/loa/loa-helper` was 35456 bytes with a 0x1cb0 byte `.text` and a
`.tbss` section, where `boot/loa-helper.c` built then gave 37768 to 39424
bytes with a 0x15a0 byte `.text` and no `.tbss`, and the two `loa-helper` copies
differed from each other (both were rebuilt from the current source on 2026-11-29,
#118; that build's version is recorded, but zig output still differs between versions). The
tracked binaries may therefore predate the current sources. `libloa_selinux_stub.so`
and `loa-thp-launcher` were not built with the NDK that `tools/build.sh` names
(Homebrew clang 21.1.8 and an Android clang 22.0.1 build, newer than NDK r30's
clang 21), and neither NDK r29 nor r30 reproduced them. The two NDK helpers that
link vendor libraries stay prebuilt (their provenance is the row above).

To replace a tracked binary, rebuild it with `tools/build.sh`, commit it in the
same pull request as the source change, update its sha256 here, and test it on a
tablet.
