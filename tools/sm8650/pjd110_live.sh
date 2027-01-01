#!/system/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Stream to an existing privileged ADB shell. No files are created on the phone.
set -eu
[ "$(id -u)" = 0 ] && [ "$(getprop ro.product.model)" = PJD110 ] &&
    [ "$(getprop ro.build.display.id)" = 'PJD110_16.0.10.501(CN01)' ] &&
    [ "$(uname -r)" = '6.1.141-android14-11-o-g659d588fa0da' ] || exit 1
slot=$(getprop ro.boot.slot_suffix)
case "$slot" in _a|_b) ;; *) exit 1 ;; esac

echo '# identity'
for key in ro.build.display.id ro.boot.dtb_idx ro.boot.dtbo_idx ro.soc.model \
    ro.boot.load_modules_parallel ro.boot.audio ro.vendor.qti.load_dlkm.service \
    init.svc.gki.modprobe init.svc.vendor.modprobe init.svc.load_dlkm \
    vendor.all.modules.ready sys.boot_completed; do
    echo "$key=$(getprop "$key")"
done
echo "kernel=$(uname -r)"
echo "page_size=$(getconf PAGE_SIZE)"
echo "mode=$(getenforce)"
echo "soc=$(cat /sys/devices/soc0/soc_id)"
echo "revision=$(cat /sys/devices/soc0/revision)"
echo "project=$(cat /proc/oplusVersion/prjName)"
echo "pcb=$(cat /proc/oplusVersion/pcbVersion)"
echo "ftm=$(cat /sys/systeminfo/ftmmode)"

echo '# partitions'
partition() {
    bytes=$(blockdev --getsize64 "$2")
    digest=$(sha256sum "$2")
    printf '%s %s %.64s\n' "$1" "$bytes" "$digest"
}
for p in boot init_boot vendor_boot dtbo; do
    partition "$p" "/dev/block/by-name/$p$slot"
done
for k in /sys/class/block/dm-*/dm/name; do
    read -r name < "$k"
    case "$name" in
        "vendor_dlkm$slot"|"system_dlkm$slot")
            dev=$(basename "$(dirname "$(dirname "$k")")")
            partition "$(echo "$name" | sed 's/_[ab]$//')" "/dev/block/$dev" ;;
    esac
done
echo '# loader'
root=/proc/1/root
readlink "$root/vendor/lib/modules"
readlink "$root/system/lib/modules"
sha256sum "$root"/vendor_dlkm/lib/modules/modules.load \
    "$root"/system_dlkm/lib/modules/*/modules.load \
    "$root"/vendor/bin/vendor_modprobe.sh "$root"/vendor/bin/system_dlkm_modprobe.sh \
    "$root"/vendor/etc/init/hw/init.qti.kernel.rc "$root"/vendor/etc/init/nicmd.rc

echo '# modules'
awk '{print $1, $5}' /proc/modules
echo '# notes'
sha256sum /sys/module/*/notes/.note.gnu.build-id
echo '# drivers'
# Count device links only. Exclude the link back to the module itself.
for m in /sys/module/*; do
    n=0
    count=0
    for drv in "$m"/drivers/*; do
        [ -L "$drv" ] || continue
        n=$((n+1))
        for dev in "$drv"/*; do
            if [ -L "$dev" ] && [ "$dev" != "$drv/module" ]; then
                count=$((count+1))
            fi
        done
    done
    printf '%s %s %s\n' "${m##*/}" "$n" "$count"
done
echo '# policies'
for p in /sys/devices/system/cpu/cpufreq/policy*; do
    printf '%s\t%s\t%s\t%s\n' "${p##*/}" "$(cat "$p/related_cpus")" \
        "$(cat "$p/scaling_driver")" "$(cat "$p/scaling_governor")"
done
echo '# cooling'
for t in /sys/class/thermal/thermal_zone*; do
    read -r zone < "$t/type"
    for f in "$t"/cdev[0-9]*; do
        [ -L "$f" ] || continue
        read -r name < "$f/type"
        case "$name" in
            cpu-hotplug*|thermal-pause-*|pause-cpu*)
                read -r idx < "$f"_trip_point
                read -r trip < "$t/trip_point_$idx"_temp
                read -r hyst < "$t/trip_point_$idx"_hyst
                printf '%s %s %s %s\n' "$zone" "$name" "$trip" "$hyst" ;;
        esac
    done
done
echo '# end'
