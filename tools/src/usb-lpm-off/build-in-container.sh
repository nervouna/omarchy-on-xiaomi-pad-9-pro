#!/bin/bash
# Runs in a Debian 13 arm64 container. /w is the work folder.
set -ex
export DEBIAN_FRONTEND=noninteractive
apt-get -qq update >/dev/null
apt-get -qq install -y dwarves clang-19 lld-19 llvm-19 make gcc libc6-dev flex bison bc libssl-dev libelf-dev libdw-dev zlib1g-dev python3 curl ca-certificates kmod cpio perl xz-utils >/dev/null
mkdir -p /k && cd /k
tar xzf /w/common.tar.gz
sed 's/\r$//' /w/rel/kernel.config > .config
export PATH=/usr/lib/llvm-19/bin:$PATH
M="make ARCH=arm64 LLVM=1 -j$(nproc)"
$M olddefconfig
diff <(grep -E '^(CONFIG|# CONFIG)' /w/rel/kernel.config | sort) <(grep -E '^(CONFIG|# CONFIG)' .config | sort) > /w/config.diff || true
echo "6.12.69-android16-6-nitian2-4k" > /tmp/rel
$M KERNELRELEASE=$(cat /tmp/rel) modules_prepare
cat /w/rel/vmlinux.symvers > Module.symvers
echo "#define UTS_RELEASE \"$(cat /tmp/rel)\"" > include/generated/utsrelease.h
touch protected_module_names_list; mkdir -p /m; touch /m/protected_module_names_list; cp /w/mod/* /m/
echo 'obj-m := loa_usb_lpm_off.o
ccflags-y := -I$(srctree)/drivers/usb/dwc3' > /m/Makefile
$M KERNELRELEASE=$(cat /tmp/rel) M=/m CONFIG_DEBUG_INFO_BTF_MODULES= modules
cp /m/loa_usb_lpm_off.ko /w/
modinfo /w/loa_usb_lpm_off.ko; modprobe --dump-modversions /w/loa_usb_lpm_off.ko
