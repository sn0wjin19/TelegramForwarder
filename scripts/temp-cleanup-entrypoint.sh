#!/usr/bin/env bash
set -u

# Fixed root: never accept an arbitrary deletion directory from configuration.
temp_root=/app/temp
retention=${TEMP_CLEANUP_RETENTION_SECONDS:-86400}
interval=${TEMP_CLEANUP_INTERVAL_SECONDS:-3600}
for value in "$retention" "$interval"; do
    if [[ ! $value =~ ^[1-9][0-9]{0,8}$ ]]; then
        echo '[temp-cleanup] retention and interval must be positive integer seconds' >&2
        exit 2
    fi
done
if [[ -L $temp_root || ! -d $temp_root || $(readlink -f -- "$temp_root") != /app/temp ]]; then
    echo '[temp-cleanup] refusing an unexpected temp directory' >&2
    exit 2
fi

cleanup_once() {
    local dry_run=$1 now file before device inode size modified changed fd busy
    local removed=0 bytes=0 skipped_open=0 errors=0
    now=$(date +%s)
    while IFS= read -r -d '' file; do
        before=$(stat -c '%d %i %s %Y %Z' -- "$file" 2>/dev/null) || continue
        read -r device inode size modified changed <<< "$before"
        # ctime also protects newly downloaded files carrying an old source mtime.
        if (( now - modified <= retention || now - changed <= retention )); then
            continue
        fi
        busy=false
        for fd in /proc/[0-9]*/fd/*; do
            if [[ $file -ef $fd ]]; then
                busy=true
                break
            fi
        done
        if $busy; then
            ((skipped_open+=1))
            continue
        fi
        # Recheck identity, size and timestamps after the open-file scan.
        [[ -f $file && ! -L $file ]] || continue
        [[ $(stat -c '%d %i %s %Y %Z' -- "$file" 2>/dev/null) == "$before" ]] || continue
        if [[ $dry_run == true ]] || rm -- "$file" 2>/dev/null; then
            ((removed+=1, bytes+=size))
        else
            ((errors+=1))
        fi
    done < <(find "$temp_root" -xdev -type f -print0)
    printf '[temp-cleanup] dry_run=%s files=%s bytes=%s skipped_open=%s errors=%s\n' \
        "$dry_run" "$removed" "$bytes" "$skipped_open" "$errors"
    (( errors == 0 ))
}

case ${1:-} in
    --dry-run) cleanup_once true; exit $? ;;
    --once) cleanup_once false; exit $? ;;
    '') echo '[temp-cleanup] application command required' >&2; exit 2 ;;
esac

printf '[temp-cleanup] enabled retention_seconds=%s interval_seconds=%s root=%s\n' \
    "$retention" "$interval" "$temp_root"
(
    while :; do
        cleanup_once false
        sleep "$interval"
    done
) &
# Keep the application as PID 1 so Docker stop/restart retains its normal signals.
exec "$@"
