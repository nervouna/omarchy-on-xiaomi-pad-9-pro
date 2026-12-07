#!/bin/bash
# Runs inside the disposable build root (builder/build-image.sh):
#   patched Aquamarine -> /build/out/aquamarine-VER-REL-aarch64.pkg.tar.zst
#   Mesa with KGSL -> /build/out/mesa (installed as /opt/omarchy-android/mesa)
# Aquamarine comes first, so its checks fail before the long Mesa build.
# Args: JOBS AQUAMARINE_VERSION PKGREL OMARCHY_BASE (Omarchy's aquamarine pkgver-pkgrel)
set -Eeuo pipefail
JOBS=$1 AQVER=$2 AQREL=$3 AQBASE=$4
O=/build/out; mkdir -p $O

# Aquamarine: Omarchy's build, which Omarchy's Hyprland is built against, plus our
# patch; packaged so pacman owns the files (IgnorePkg keeps it). The stock
# aquamarine this root installs is Omarchy's: the checks compare ours with it.
# A failed check is reported, the others still run, and the build stops after
# the last one.
bad=0
nok() { echo "aquamarine: FAILED: $*"; bad=1; }

# The stock aquamarine must be the Omarchy build the vendored patches come from.
stock=$(pacman -Q aquamarine | cut -d' ' -f2)
echo "aquamarine: stock $stock in the builder root, Omarchy base $AQBASE in builder/pins.conf"
[ "$stock" = "$AQBASE" ] || nok "the stock aquamarine is $stock, not $AQBASE: rebuild on Omarchy's new aquamarine (docs/maintenance.md, \"Aquamarine\")"
[ "${AQBASE%-*}" = "$AQVER" ] || nok "AQUAMARINE_TAG v$AQVER is not the pkgver of $AQBASE"

# Our version as pacman compares it: a Hyprland that needs Omarchy's base (or
# older) accepts ours; one that needs any later Omarchy or Arch aquamarine does
# not, so the guard hook stops that update instead of keeping an ABI-older library.
ours=$AQVER-$AQREL bver=${AQBASE%-*} brel=${AQBASE##*-}
case $brel in
    *.*) nrel=${brel%.*}.$((10#${brel##*.} + 1)) ;;
    *) nrel=$brel.1 ;;
esac
vcheck() {  # yes|no VERSION WHAT: whether ours must satisfy aquamarine>=VERSION
    local r s=no
    r=$(vercmp "$ours" "$2"); [ "$r" -lt 0 ] || s=yes
    echo "aquamarine: vercmp $ours $2 = $r, so aquamarine>=$2 ($3) is satisfied: $s"
    [ "$s" = "$1" ] || nok "$ours must$([ "$1" = yes ] || echo " not") satisfy aquamarine>=$2"
}
vcheck yes "$AQBASE" "Omarchy's base"
vcheck no "$bver-$nrel" "Omarchy's next pkgrel"
vcheck no "$bver-$((10#${brel%%.*} + 1))" "next pkgrel"
vcheck no "${bver%.*}.$((10#${bver##*.} + 1))-1" "next pkgver"

# Omarchy's patches in its PKGBUILD's order and the way it applies them, then ours.
Q=/build/patches n=0
while read -r p || [ -n "$p" ]; do
    case $p in '' | '#'*) continue ;; esac
    patch -d /build/aquamarine -Np1 --fuzz=0 -i "$Q/aquamarine-omarchy/$p"
    echo "aquamarine: applied Omarchy's $p"; n=$((n + 1))
done < $Q/aquamarine-omarchy/series
[ "$n" = "$(find $Q/aquamarine-omarchy -name '*.patch' | wc -l)" ] ||
    { echo "aquamarine: series lists $n patches, not every patches/aquamarine-omarchy/*.patch"; exit 1; }
for p in "$Q"/aquamarine-0001-*.patch; do
    patch -d /build/aquamarine -Np1 --fuzz=0 -i "$p"
    echo "aquamarine: applied ours, ${p##*/}"
done
echo "aquamarine: applied Omarchy's $AQBASE series ($n patches) and ours, fuzz 0"

P=/build/aq-pkg; rm -rf $P
# makepkg's flags, as the stock package is compiled with: its -D_GLIBCXX_ASSERTIONS
# makes the library define std::string members (_M_replace_cold) the stock one
# exports. Only for this configure; Mesa keeps its own flags.
(
    set +u
    # shellcheck source=/dev/null
    . /etc/makepkg.conf
    export CFLAGS CXXFLAGS LDFLAGS
    echo "aquamarine: CXXFLAGS=$CXXFLAGS LDFLAGS=$LDFLAGS (/etc/makepkg.conf)"
    cmake -S /build/aquamarine -B /build/aq-build -G Ninja -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_INSTALL_PREFIX=/usr -W no-dev
)
cmake --build /build/aq-build -j "$JOBS"
DESTDIR=$P cmake --install /build/aq-build
install -Dm644 /build/aquamarine/LICENSE -t $P/usr/share/licenses/aquamarine

# Omarchy's Hyprland is built against the stock package's headers: ours must
# export every strongly defined dynamic symbol of the stock library. Weak ones
# (nm types W w V v: template and inline instantiations) are exempt, since a
# consumer defines those itself; the ones ours lacks are listed.
# build-image.sh checks what the installed Hyprland actually imports. Unless both
# libraries can be read, the build fails.
lib="" n=0
for f in $(pacman -Qlq aquamarine | grep '^/usr/lib/libaquamarine\.so\.'); do
    if [ -f "$f" ] && [ ! -L "$f" ]; then lib=$f; n=$((n + 1)); fi
done
if [ "$n" != 1 ] || [ ! -f "$P$lib" ] || [ -L "$P$lib" ]; then
    echo "aquamarine: cannot compare symbols: $n stock libraries ($lib), ours ${P}${lib:-/usr/lib/libaquamarine.so.*}"; exit 1
fi
nm -D --defined-only "$lib" > /build/aq-stock.nm
nm -D --defined-only "$P$lib" > /build/aq-ours.nm
awk '$(NF - 1) !~ /^[WwVv]$/ { print $NF }' /build/aq-stock.nm | LC_ALL=C sort -u > /build/aq-stock.strong
awk '$(NF - 1) ~ /^[WwVv]$/ { print $NF }' /build/aq-stock.nm | LC_ALL=C sort -u > /build/aq-stock.weak
awk '{ print $NF }' /build/aq-ours.nm | LC_ALL=C sort -u > /build/aq-ours.syms
LC_ALL=C comm -23 /build/aq-stock.strong /build/aq-ours.syms > /build/aq-missing.syms
LC_ALL=C comm -23 /build/aq-stock.weak /build/aq-ours.syms > /build/aq-skipped.syms
ns=$(wc -l < /build/aq-stock.strong) nw=$(wc -l < /build/aq-stock.weak) no=$(wc -l < /build/aq-ours.syms)
nmiss=$(wc -l < /build/aq-missing.syms) nskip=$(wc -l < /build/aq-skipped.syms)
adopt=$(grep -c showsAdoptedPicture /build/aq-ours.syms || true)
echo "aquamarine symbols: stock $stock ${lib##*/} defines $ns strong and $nw weak, ours $no; strong missing from ours $nmiss, weak skipped and not in ours $nskip (showsAdoptedPicture symbols in ours: $adopt)"
awk 'NR == FNR { m[$1]; next } $NF in m { print "aquamarine: skipped weak, not in ours:", $(NF - 1), $NF }' /build/aq-skipped.syms /build/aq-stock.nm
[ "$ns" -gt 0 ] || nok "the stock library defines no strong symbols: cannot compare"
if [ "$nmiss" -gt 0 ]; then
    awk 'NR == FNR { m[$1]; next } $NF in m { print "aquamarine: missing", $(NF - 1), $NF }' /build/aq-missing.syms /build/aq-stock.nm
    nok "ours lacks $nmiss strong symbols of the stock $stock"
fi

# Our patch's three behaviours are in the library: the split primary plane,
# DMA-heap scanout and the forced MODE_ID on modeset.
lack=""
for s in AQ_DRM_SPLIT_PRIMARY AQ_DRM_DMA_HEAP AQ_DRM_FORCE_MODE_ID; do
    grep -aq "$s" "$P$lib" || lack="$lack $s"
done
for s in planePropsRect CDMAHeapAllocator; do
    grep -q "$s" /build/aq-ours.syms || lack="$lack $s"
done
if [ -z "$lack" ]; then
    echo "aquamarine: our patch is in the library: split primary plane (AQ_DRM_SPLIT_PRIMARY, planePropsRect), DMA-heap scanout (AQ_DRM_DMA_HEAP, CDMAHeapAllocator), forced MODE_ID (AQ_DRM_FORCE_MODE_ID)"
else
    nok "our patch is not in the library, it lacks:$lack"
fi
[ "$bad" = 0 ] || { echo "aquamarine: checks failed (above)"; exit 1; }

# Package a DESTDIR tree without makepkg (this kernel may lack SysV IPC, which
# stock fakeroot needs). The metadata mirrors Arch Linux ARM's aquamarine (this
# root's own pacman.conf has no [omarchy]).
# mkpkg DIR NAME VERSION-REL DESC URL LICENSE [provides=..|depend=..]...
mkpkg() {
    local dir=$1 name=$2 ver=$3 desc=$4 url=$5 lic=$6; shift 6
    {
        echo "pkgname = $name"; echo "pkgbase = $name"; echo "pkgver = $ver"
        echo "pkgdesc = $desc"; echo "url = $url"; echo "builddate = $(date +%s)"
        echo "packager = omarchy-on-xiaomi-pad-9-pro builder"
        echo "size = $(du -sb "$dir" | cut -f1)"; echo "arch = aarch64"; echo "license = $lic"
        for x in "$@"; do echo "${x%%=*} = ${x#*=}"; done
    } > "$dir/.PKGINFO"
    (cd "$dir" && bsdtar --zstd --uid 0 --gid 0 -cf "$O/$name-$ver-aarch64.pkg.tar.zst" .PKGINFO usr)
}
field() { LC_ALL=C pacman -Si aquamarine | sed -n "s/^$1 *: //p" | head -1; }
list() { field "$1" | tr ' ' '\n' | grep -v -e '^None$' -e '^$' || true; }
meta=()
for x in $(list Provides); do meta+=("provides=$x"); done
for x in $(list 'Depends On'); do meta+=("depend=$x"); done
mkpkg $P aquamarine "$ours" "$(field Description) (shuntian SDE split-primary build)" \
    "$(field URL)" BSD-3-Clause "${meta[@]}"

# Mesa: freedreno (GL) + turnip (Vulkan) on the KGSL kernel interface. No LLVM
# (no llvmpipe): this tree lives outside pacman, and a libLLVM it linked would
# vanish with the next llvm-libs upgrade. Software fallback is the system Mesa.
MESA=/opt/omarchy-android/mesa
meson setup /build/mesa-build /build/mesa --prefix=/usr \
    -Dplatforms=x11,wayland -Dgallium-drivers=freedreno,zink,virgl -Dllvm=disabled \
    -Dgallium-va=disabled -Dgallium-mediafoundation=disabled \
    -Dvulkan-drivers=freedreno -Dvulkan-layers= -Degl=enabled -Dgles2=enabled \
    -Dglvnd=enabled -Dglx=dri -Dlibunwind=disabled -Dintel-rt=disabled \
    -Dmicrosoft-clc=disabled -Dvalgrind=disabled -Dgles1=disabled \
    -Dfreedreno-kmds=kgsl -Dbuildtype=release
meson compile -C /build/mesa-build -j "$JOBS"
DESTDIR=$O/mesa/root meson install -C /build/mesa-build
icd=$(find $O/mesa/root/usr/share/vulkan/icd.d -name '*freedreno*.json' | head -1)
python3 - "$icd" "$O/mesa/freedreno_icd.json" "$MESA/root/usr/lib/libvulkan_freedreno.so" <<'PY'
import json, sys
src, dst, lib = sys.argv[1:]
d = json.load(open(src)); d["ICD"]["library_path"] = lib
json.dump(d, open(dst, "w"), indent=4); open(dst, "a").write("\n")
PY

ls -l $O
