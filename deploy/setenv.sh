#!/bin/bash
set -Eeuo pipefail

BASE_DIR="/home/zlg"
# Only installation staging uses tmpfs; installed programs remain under BASE_DIR.
STAGING_DIR=${STAGING_DIR:-/run/em1000-install}
ZIP_FILE=${ZIP_FILE:-${STAGING_DIR}/EM1000config.zip}
WORK_DIR="${STAGING_DIR}/EM1000config"

MYSQL_PASS="qwer1234"
VENV_DIR="/home/zlg/myenv"
LOG_FILE="/home/zlg/install_em1000.log"

# 1=允许格式化NVMe，0=不格式化
ENABLE_NVME_FORMAT=1
ENABLE_ROOT_PASSWORD_LOGIN=${ENABLE_ROOT_PASSWORD_LOGIN:-0}
CLEANUP_INSTALL_FILES=${CLEANUP_INSTALL_FILES:-0}
PYTHON_BIN=${PYTHON_BIN:-/usr/bin/python3.13}

exec > >(tee -a "$LOG_FILE") 2>&1

log()  { echo -e "\033[32m[INFO]\033[0m $*"; }
warn() { echo -e "\033[33m[WARN]\033[0m $*"; }
err()  { echo -e "\033[31m[ERROR]\033[0m $*"; exit 1; }

trap 'warn "Install failed at line $LINENO, check log: $LOG_FILE"' ERR
create_zlgmcu_dir()
{
    log "Create /home/zlgmcu directory"

    mkdir -p /home/zlgmcu

    chmod 755 /home/zlgmcu
}
require_root()
{
    [ "$(id -u)" = "0" ] || err "Please run as root"
}

check_basic()
{
    log "Check basic environment"

    command -v unzip >/dev/null 2>&1 || err "unzip not found"
    command -v tar >/dev/null 2>&1 || err "tar not found"
    command -v systemctl >/dev/null 2>&1 || err "systemctl not found"
    command -v findmnt >/dev/null 2>&1 || err "findmnt not found"
    command -v realpath >/dev/null 2>&1 || err "realpath not found"
    command -v "$PYTHON_BIN" >/dev/null 2>&1 || err "Python 3.13 not found: $PYTHON_BIN"
    [ "$(dpkg --print-architecture)" = arm64 ] || err "Debian arm64 is required"
    . /etc/os-release
    [ "$ID" = debian ] && [ "$VERSION_ID" = 13 ] || err "Debian 13 is required"
    if systemctl is-active --quiet python_upgrade.service; then
        err "An upgrade job is active; finish it before installing"
    fi

    df -h /
}

enable_root_ssh()
{
    log "Enable root SSH login"

    SSHD_CONFIG="/etc/ssh/sshd_config"
    [ -f "$SSHD_CONFIG" ] || err "$SSHD_CONFIG not found"

    cp "$SSHD_CONFIG" "${SSHD_CONFIG}.bak_$(date +%Y%m%d_%H%M%S)"

    grep -qE '^#?PermitRootLogin' "$SSHD_CONFIG" \
        && sed -i 's/^#\?PermitRootLogin.*/PermitRootLogin yes/' "$SSHD_CONFIG" \
        || echo "PermitRootLogin yes" >> "$SSHD_CONFIG"

    grep -qE '^#?PasswordAuthentication' "$SSHD_CONFIG" \
        && sed -i 's/^#\?PasswordAuthentication.*/PasswordAuthentication yes/' "$SSHD_CONFIG" \
        || echo "PasswordAuthentication yes" >> "$SSHD_CONFIG"

    sshd -t || err "sshd_config syntax error"

    systemctl restart ssh 2>/dev/null || systemctl restart sshd 2>/dev/null || true
}

unzip_config()
{
    log "Unzip EM1000config.zip"
    local archive_target marker
    mkdir -p "$STAGING_DIR"
    STAGING_DIR=$(realpath "$STAGING_DIR")
    WORK_DIR="$STAGING_DIR/EM1000config"
    archive_target="$STAGING_DIR/EM1000config.zip"
    marker="$STAGING_DIR/.unpack-complete"
    if [ "$ENABLE_NVME_FORMAT" = 1 ]; then
        case "$STAGING_DIR" in
            /mnt/nvme|/mnt/nvme/*) err "Do not stage installation files on the NVMe being formatted" ;;
        esac
        case "$(findmnt -n -o SOURCE -T "$STAGING_DIR")" in
            /dev/nvme0n1*) err "Staging is on the NVMe being formatted" ;;
        esac
    fi
    if [ ! -f "$ZIP_FILE" ] && [ -f "$BASE_DIR/EM1000config.zip" ]; then
        ZIP_FILE="$BASE_DIR/EM1000config.zip"
    fi
    if [ ! -f "$ZIP_FILE" ]; then
        if [ -f "$marker" ] && [ -f "$WORK_DIR/python/requirements.txt" ] && [ -d "$WORK_DIR/homezlg" ]; then
            log "Reuse verified extracted payload: $WORK_DIR"
            return
        fi
        err "Upload EM1000config.zip to $STAGING_DIR (or $BASE_DIR) first"
    fi
    # Validate before releasing an old extracted payload or moving the upload.
    unzip -tq "$ZIP_FILE" || err "Installation zip integrity check failed"
    if [ -e "$WORK_DIR" ]; then
        [ -f "$marker" ] || err "Unmanaged staging directory exists: $WORK_DIR"
        rm -rf -- "$WORK_DIR"
        rm -f -- "$marker"
    fi
    "$PYTHON_BIN" - "$ZIP_FILE" "$STAGING_DIR" "$(findmnt -n -o FSTYPE -T "$STAGING_DIR")" <<'PY'
import os
from pathlib import Path
import sys
import zipfile
archive, stage, fstype = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
with zipfile.ZipFile(archive) as z:
    expanded = sum(i.file_size for i in z.infolist())
extra_zip = 0 if archive.stat().st_dev == stage.stat().st_dev else archive.stat().st_size
required = expanded + extra_zip
fs = os.statvfs(stage)
if fs.f_bavail * fs.f_frsize < required:
    raise SystemExit('Insufficient staging filesystem space')
if fstype == 'tmpfs':
    mem = dict(line.split(':', 1) for line in Path('/proc/meminfo').read_text().splitlines())
    available = int(mem['MemAvailable'].split()[0]) * 1024
    if available < required + 384 * 1024**2:
        raise SystemExit('Insufficient available RAM for tmpfs staging plus 384 MiB runtime reserve')
print('Staging additional space: %.0f MiB; extracted payload: %.0f MiB' % (required / 1024**2, expanded / 1024**2))
PY
    if [ "$(realpath "$ZIP_FILE")" != "$archive_target" ]; then
        [ ! -e "$archive_target" ] || err "Staged zip already exists: $archive_target"
        mv -- "$ZIP_FILE" "$archive_target"
    fi
    ZIP_FILE="$archive_target"
    sha256sum "$ZIP_FILE" > "$STAGING_DIR/archive.sha256"
    unzip -o "$ZIP_FILE" -d "$STAGING_DIR"
    [ -d "$WORK_DIR" ] || err "$WORK_DIR not found"
    touch "$marker"
    # The validated extraction is sufficient for retries until reboot.
    rm -f -- "$ZIP_FILE"
    log "Temporary zip released; payload retained at $WORK_DIR until reboot"
}

install_node()
{
    log "Install NodeJS"

    NODE_TAR="${WORK_DIR}/node-v22.13.0-linux-arm64.tar.xz"
    NODE_DIR="${BASE_DIR}/node-v22.13.0-linux-arm64"

    if [ ! -d "$NODE_DIR" ]; then
        [ -f "$NODE_TAR" ] || err "$NODE_TAR not found"
        tar -xvf "$NODE_TAR" -C "$BASE_DIR"
    fi

    cat > /etc/profile.d/nodejs.sh <<EOF
export PATH=/home/zlg/node-v22.13.0-linux-arm64/bin:\$PATH
EOF

    chmod 644 /etc/profile.d/nodejs.sh

    export PATH="${NODE_DIR}/bin:$PATH"

    node -v || err "node check failed"
    npm -v  || err "npm check failed"

    rm -f -- "$NODE_TAR"
}

check_venv_available()
{
    local probe
    probe=$(mktemp -d /tmp/em1000-venv.XXXXXX)
    if "$PYTHON_BIN" -m venv "$probe" >/dev/null 2>&1; then
        rm -rf -- "$probe"
        return 0
    fi
    rm -rf -- "$probe"
    return 1
}

install_python_env()
{
    log "Install Python environment"

    command -v "$PYTHON_BIN" >/dev/null 2>&1 || err "Python 3.13 not found: $PYTHON_BIN"
    "$PYTHON_BIN" -c 'import sys,sysconfig; assert sys.implementation.name == "cpython" and sys.version_info[:2] == (3,13) and not sysconfig.get_config_var("Py_GIL_DISABLED")' || err "Standard CPython 3.13 is required"

    if ! check_venv_available; then
        DEB_DIR="${WORK_DIR}/python/offline_pkg/debs"
        [ -d "$DEB_DIR" ] || err "$DEB_DIR not found"

        install_offline_debs "$DEB_DIR" python3.13-venv

        check_venv_available || err "venv still unavailable after installing debs"
    fi

    if [ -e "$VENV_DIR" ]; then
        [ -x "$VENV_DIR/bin/python" ] || err "Existing venv is invalid; preserve it and choose a new VENV_DIR"
        "$VENV_DIR/bin/python" -c 'import sys,sysconfig; assert sys.version_info[:2] == (3,13) and not sysconfig.get_config_var("Py_GIL_DISABLED")' || err "Existing venv is not standard Python 3.13; preserve it and migrate explicitly"
    else
        "$PYTHON_BIN" -m venv "$VENV_DIR"
    fi

    [ -x "${VENV_DIR}/bin/pip" ] || err "${VENV_DIR}/bin/pip not found"

    REQ_FILE="${WORK_DIR}/python/requirements.txt"
    WHEEL_DIR="${WORK_DIR}/python/wheels"

    [ -f "$REQ_FILE" ] || err "$REQ_FILE not found"
    [ -d "$WHEEL_DIR" ] || err "$WHEEL_DIR not found"

    "${VENV_DIR}/bin/python" -m pip --isolated --disable-pip-version-check install --no-index --only-binary=:all: --find-links="$WHEEL_DIR" -r "$REQ_FILE"
    "${VENV_DIR}/bin/python" -m pip check
    "${VENV_DIR}/bin/python" -c 'import flask, flask_socketio, numpy, sqlalchemy, pymodbus, cffi; from cryptography import x509; from cryptography.hazmat.primitives.ciphers.aead import AESGCM'

    log "Python virtual environment installed successfully"
}
install_offline_debs()
(
    # Resolve selected offline packages against the device's actual status.
    local deb_dir=$1 repo deb metadata
    shift
    [ "$#" -gt 0 ] || err "No offline packages requested"
    repo=$(mktemp -d /tmp/em1000-apt.XXXXXX)
    trap 'rm -rf -- "$repo"' EXIT
    mkdir -p "$repo/debs" "$repo/lists/partial" "$repo/archives/partial" "$repo/empty"
    : > "$repo/Packages"
    for deb in "$deb_dir"/*.deb; do
        [ -f "$deb" ] || err "No offline debs in $deb_dir"
        ln -s "$deb" "$repo/debs/$(basename "$deb")"
        metadata=$(dpkg-deb --field "$deb")
        printf '%s\nFilename: debs/%s\nSize: %s\nSHA256: %s\n\n' \
            "$metadata" "$(basename "$deb")" "$(stat -c %s "$deb")" \
            "$(sha256sum "$deb" | cut -d ' ' -f 1)" >> "$repo/Packages"
    done
    printf 'deb [trusted=yes] file:%s ./\n' "$repo" > "$repo/sources.list"
    cat > "$repo/apt.conf" <<EOF
Dir::Etc::parts "$repo/empty";
Dir::Etc::main "$repo/no-system-config";
Dir::Etc::sourcelist "$repo/sources.list";
Dir::Etc::sourceparts "$repo/empty";
Dir::Etc::preferences "$repo/no-preferences";
Dir::Etc::preferencesparts "$repo/empty";
Dir::State::lists "$repo/lists";
Dir::State::status "/var/lib/dpkg/status";
Dir::Cache::archives "$repo/archives";
Dir::Cache::pkgcache "$repo/pkgcache.bin";
Dir::Cache::srcpkgcache "$repo/srcpkgcache.bin";
APT::Sandbox::User "root";
APT::Install-Recommends "false";
Acquire::Languages "none";
EOF
    export APT_CONFIG="$repo/apt.conf"
    export DEBIAN_FRONTEND=noninteractive
    apt-get update
    apt-get --yes --no-remove --no-install-recommends -o Dpkg::Options::=--force-confold install "$@"
)

install_web_runtime()
{
    log "Install Debian 13 ARM64 Nginx, curl and image/XML runtime libraries"
    local bundle="$WORK_DIR/web/offline_pkg"
    bash "$bundle/install-web-runtime.sh"
}

install_compat_runtime()
{
    log "Check OpenSSL 1.1 and MySQL client runtime libraries"
    local cache
    local -a packages=()
    cache=$(ldconfig -p)
    if ! grep -E '^[[:space:]]*libssl\.so\.1\.1[[:space:]]' <<< "$cache" >/dev/null ||
       ! grep -E '^[[:space:]]*libcrypto\.so\.1\.1[[:space:]]' <<< "$cache" >/dev/null; then
        packages+=(libssl1.1)
    fi
    if ! grep -E '^[[:space:]]*libncurses\.so\.6[[:space:]]' <<< "$cache" >/dev/null; then
        packages+=(libncurses6)
    fi
    if [ "${#packages[@]}" -gt 0 ]; then
        install_offline_debs "$WORK_DIR/python/offline_pkg/debs" "${packages[@]}"
        ldconfig
    fi
}

check_binary_runtime()
{
    local binary=$1 report
    if ! report=$(LC_ALL=C ldd "$binary" 2>&1); then
        printf '%s\n' "$report"
        err "Cannot check runtime libraries: $binary"
    fi
    if grep -F 'not found' <<< "$report" >/dev/null; then
        printf '%s\n' "$report"
        err "Missing runtime libraries for $binary; installation stopped before starting it"
    fi
}

nvme_mount_targets()
{
    local device_ids
    device_ids=$(lsblk -nr -o MAJ:MIN /dev/nvme0n1) || return 1
    [ -n "$device_ids" ] || return 1
    "$PYTHON_BIN" - "$device_ids" <<'PYMOUNTS'
import re
import sys
ids = set(sys.argv[1].split())
targets = set()
with open('/proc/self/mountinfo') as mounts:
    for line in mounts:
        fields = line.split()
        if fields[2] in ids:
            target = re.sub(r'\\([0-7]{3})', lambda m: chr(int(m[1], 8)), fields[4])
            if '\n' in target:
                raise SystemExit('Unsupported newline in NVMe mount path')
            targets.add(target)
for target in sorted(targets, key=lambda x: (x.count('/'), len(x)), reverse=True):
    print(target)
PYMOUNTS
}

unmount_nvme_for_format()
{
    local targets target unit state
    local -a units=()
    targets=$(nvme_mount_targets) || err "Cannot enumerate NVMe mounts"
    while IFS= read -r target; do
        case "$target" in
            /|/usr|/var|/home|/boot|/boot/efi)
                err "Refusing to format NVMe containing system mount $target" ;;
        esac
    done <<< "$targets"

    if systemctl is-active --quiet goose_middle.service; then
        NVME_GOOSE_WAS_ACTIVE=1
    fi
    # Stop consumers before unmounting; stop automount to prevent remount on access.
    for unit in python_app.service upgrade_status.service doping.service \
                tems.service lc_data.service goose_middle.service g3-https.service \
                mysql.service mysqld.service mariadb.service mnt-nvme.automount; do
        state=$(systemctl show "$unit" -p LoadState --value 2>/dev/null) || state=not-found
        if [ "$state" = loaded ]; then
            units+=("$unit")
        fi
    done
    if [ "${#units[@]}" -gt 0 ]; then
        log "Stop services before NVMe format: ${units[*]}"
        systemctl stop "${units[@]}" || err "Cannot stop services before NVMe format"
    fi
    targets=$(nvme_mount_targets) || err "Cannot enumerate NVMe mounts"
    while IFS= read -r target; do
        [ -n "$target" ] || continue
        log "Unmount NVMe: $target"
        if ! umount -- "$target"; then
            findmnt -R -- "$target" || true
            if command -v fuser >/dev/null 2>&1; then
                fuser -vm -- "$target" || true
            fi
            err "NVMe is busy at $target; partitioning and formatting cancelled"
        fi
    done <<< "$targets"
    targets=$(nvme_mount_targets) || err "Cannot verify NVMe unmount"
    [ -z "$targets" ] || err "NVMe still mounted: $targets"
}

prepare_nvme_if_exist()
{
    log "Detect NVMe"

    MYSQL_DATADIR="/data/mysql"

    if [ ! -b /dev/nvme0n1 ]; then
        warn "NVMe not found, use /data/mysql"
        mkdir -p "$MYSQL_DATADIR"
        return
    fi

    log "NVMe found: /dev/nvme0n1"

    if [ "$ENABLE_NVME_FORMAT" = "1" ]; then
        warn "NVMe format is enabled. This will erase /dev/nvme0n1."
        log "Formatting NVMe as selected by ENABLE_NVME_FORMAT=1"

        unmount_nvme_for_format

        parted /dev/nvme0n1 --script mklabel gpt
        parted /dev/nvme0n1 --script mkpart primary ext4 0% 100%
        partprobe /dev/nvme0n1
        sleep 5

        # Check again after udev/partition discovery: an automounter may have raced us.
        local remaining_mounts
        remaining_mounts=$(nvme_mount_targets) || err "Cannot verify NVMe mounts before mkfs"
        [ -z "$remaining_mounts" ] || err "NVMe was remounted; formatting cancelled: $remaining_mounts"
        mkfs.ext4 -F -L nvme_data /dev/nvme0n1p1
        sleep 5
    else
        warn "ENABLE_NVME_FORMAT=0, skip NVMe format"
    fi

    [ -b /dev/nvme0n1p1 ] || err "/dev/nvme0n1p1 not found"

    mkdir -p /mnt/nvme

    if ! mountpoint -q /mnt/nvme; then
        mount /dev/nvme0n1p1 /mnt/nvme
    fi

    mountpoint -q /mnt/nvme || err "/mnt/nvme mount failed"

    UUID="$(blkid -s UUID -o value /dev/nvme0n1p1 || true)"
    [ -n "$UUID" ] || err "failed to get NVMe UUID"

    sed -i '\#/mnt/nvme#d' /etc/fstab
    echo "UUID=${UUID} /mnt/nvme ext4 defaults,noatime,commit=60,nofail 0 2" >> /etc/fstab

    mount -a
    mountpoint -q /mnt/nvme || err "/mnt/nvme mount failed after mount -a"

    MYSQL_DATADIR="/mnt/nvme/mysqldata"
    mkdir -p "$MYSQL_DATADIR"

    log "MySQL datadir: $MYSQL_DATADIR"
}
ensure_mysql_user()
{
    log "Ensure mysql user and group"

    if ! getent group mysql >/dev/null 2>&1; then
        groupadd -r mysql
    fi

    if ! id mysql >/dev/null 2>&1; then
        if [ -x /usr/sbin/nologin ]; then
            NOLOGIN="/usr/sbin/nologin"
        elif [ -x /sbin/nologin ]; then
            NOLOGIN="/sbin/nologin"
        else
            NOLOGIN="/bin/false"
        fi

        useradd -r -g mysql -s "$NOLOGIN" -d /nonexistent mysql
    fi

    id mysql
}
update_mysql_datadir_in_cnf()
{
    log "Update MySQL datadir and InnoDB paths in /etc/my.cnf"

    [ -f /etc/my.cnf ] || err "/etc/my.cnf not found"
    cp /etc/my.cnf /etc/my.cnf.bak_$(date +%Y%m%d_%H%M%S)

    # datadir
    if grep -qE '^[[:space:]]*datadir[[:space:]]*=' /etc/my.cnf; then
        sed -i "s#^[[:space:]]*datadir[[:space:]]*=.*#datadir = ${MYSQL_DATADIR}#g" /etc/my.cnf
    elif grep -qE '^\[mysqld\]' /etc/my.cnf; then
        sed -i "/^\[mysqld\]/a datadir = ${MYSQL_DATADIR}" /etc/my.cnf
    else
        echo -e "[mysqld]\ndatadir = ${MYSQL_DATADIR}" >> /etc/my.cnf
    fi

    # innodb_data_home_dir
    if grep -qE '^[[:space:]]*innodb_data_home_dir[[:space:]]*=' /etc/my.cnf; then
        sed -i "s#^[[:space:]]*innodb_data_home_dir[[:space:]]*=.*#innodb_data_home_dir = ${MYSQL_DATADIR}#g" /etc/my.cnf
    else
        sed -i "/^\[mysqld\]/a innodb_data_home_dir = ${MYSQL_DATADIR}" /etc/my.cnf
    fi

    # innodb_log_group_home_dir
    if grep -qE '^[[:space:]]*innodb_log_group_home_dir[[:space:]]*=' /etc/my.cnf; then
        sed -i "s#^[[:space:]]*innodb_log_group_home_dir[[:space:]]*=.*#innodb_log_group_home_dir = ${MYSQL_DATADIR}#g" /etc/my.cnf
    else
        sed -i "/^\[mysqld\]/a innodb_log_group_home_dir = ${MYSQL_DATADIR}" /etc/my.cnf
    fi

    grep -E 'datadir|innodb_data_home_dir|innodb_log_group_home_dir' /etc/my.cnf
}

wait_mysql_socket()
{
    for i in $(seq 1 60); do
        if [ -S /tmp/mysql.sock ]; then
            log "MySQL socket ready"
            return 0
        fi
        sleep 1
    done

    err "MySQL socket not ready after 60 seconds"
}

stop_mysql_process()
{
    pkill -9 mysqld_safe 2>/dev/null || true
    pkill -9 mysqld 2>/dev/null || true
    sleep 3
    rm -f /tmp/EM-1000.pid /tmp/mysql.sock /tmp/mysqld.pid
}

install_mysql()
{
    log "Install MySQL"

    [ -f "${WORK_DIR}/my.cnf" ] || err "my.cnf not found"

    cd "$WORK_DIR"

    if [ ! -d "/usr/local/mysql" ]; then
        [ -f "${WORK_DIR}/usr.tar.gz" ] || err "usr.tar.gz not found"
        mkdir -p /usr/local
        "$PYTHON_BIN" - "$WORK_DIR/usr.tar.gz" <<'PY'
import shutil
import sys
import tarfile
with tarfile.open(sys.argv[1], 'r|gz') as archive:
    required = sum(m.size for m in archive if m.isfile())
if shutil.disk_usage('/usr/local').free < required + 128 * 1024**2:
    raise SystemExit('Insufficient /usr/local space for MySQL plus 128 MiB reserve; remove obsolete installation copies first')
print('MySQL final installation space: %.0f MiB' % (required / 1024**2))
PY
        local mysql_stage
        mysql_stage=$(mktemp -d /usr/local/.em1000-mysql.XXXXXX)
        # Extract on the destination filesystem; rename avoids a second full copy.
        if ! tar -xzvf "$WORK_DIR/usr.tar.gz" -C "$mysql_stage" --strip-components=2 usr/local/mysql; then
            rm -rf -- "$mysql_stage"
            err "MySQL archive extraction failed"
        fi
        if [ ! -x "$mysql_stage/mysql/bin/mysqld" ] || [ ! -x "$mysql_stage/mysql/bin/mysql" ]; then
            rm -rf -- "$mysql_stage"
            err "MySQL archive is missing executable server/client files"
        fi
        mv "$mysql_stage/mysql" /usr/local/mysql
        rmdir "$mysql_stage"
    else
        warn "/usr/local/mysql already exists"
    fi
    [ -x /usr/local/mysql/bin/mysqld ] || err "Existing MySQL installation is incomplete"
    check_binary_runtime /usr/local/mysql/bin/mysqld
    check_binary_runtime /usr/local/mysql/bin/mysql
    rm -f -- "$WORK_DIR/usr.tar.gz"
    log "MySQL archive released from staging"

    cp "${WORK_DIR}/my.cnf" /etc/my.cnf

    update_mysql_datadir_in_cnf

    ensure_mysql_user

    mkdir -p "$MYSQL_DATADIR" /var/log/mysql
    chown -R mysql:mysql "$MYSQL_DATADIR" /var/log/mysql
    chmod 750 "$MYSQL_DATADIR" /var/log/mysql

    stop_mysql_process

    cd /usr/local/mysql

    FIRST_INIT=0

    if [ ! -d "${MYSQL_DATADIR}/mysql" ]; then
        log "Initializing MySQL datadir: ${MYSQL_DATADIR}"

        bin/mysqld --initialize \
            --user=root \
            --basedir=/usr/local/mysql \
            --datadir="$MYSQL_DATADIR" \
            --character-set-server=utf8mb4 \
            --collation-server=utf8mb4_general_ci \
            --explicit_defaults_for_timestamp=1

        bin/mysql_ssl_rsa_setup --datadir="$MYSQL_DATADIR"

        FIRST_INIT=1
    else
        warn "MySQL datadir already initialized, skip initialize"
    fi

    stop_mysql_process

    log "Start MySQL with skip-grant-tables"

    bin/mysqld_safe \
        --defaults-file=/etc/my.cnf \
        --user=root \
        --skip-grant-tables \
        --skip-networking &

    wait_mysql_socket

    if [ "$FIRST_INIT" = "1" ]; then

        log "Configure MySQL root password and remote access"

        cat > /tmp/mysql_init.sql <<EOF
FLUSH PRIVILEGES;
CREATE USER IF NOT EXISTS 'root'@'localhost' IDENTIFIED BY '${MYSQL_PASS}';
CREATE USER IF NOT EXISTS 'root'@'%' IDENTIFIED BY '${MYSQL_PASS}';
GRANT ALL PRIVILEGES ON *.* TO 'root'@'localhost' WITH GRANT OPTION;
GRANT ALL PRIVILEGES ON *.* TO 'root'@'%' WITH GRANT OPTION;
UPDATE mysql.user SET authentication_string=PASSWORD('${MYSQL_PASS}') WHERE User='root';
FLUSH PRIVILEGES;
EOF

        bin/mysql -u root < /tmp/mysql_init.sql || err "mysql init sql failed"

        touch "${MYSQL_DATADIR}/.mysql_root_set"
        chown mysql:mysql "${MYSQL_DATADIR}/.mysql_root_set"

    else
        warn "MySQL datadir already initialized, skip SQL init"
    fi

    bin/mysqladmin -u root -p"${MYSQL_PASS}" shutdown 2>/dev/null || true

    stop_mysql_process

    log "MySQL install/config finished"
}

install_zlog()
{
    log "Install zlog"

    [ -f "${WORK_DIR}/zlog-1.2-runtime.tar.gz" ] || err "zlog package not found"

    tar -xzvf "${WORK_DIR}/zlog-1.2-runtime.tar.gz" -C /
}

config_ldconfig()
{
    log "Configure ldconfig"

    echo "/usr/local/mysql/lib" > /etc/ld.so.conf.d/mysql.conf
    ldconfig

    ldconfig -p | grep libmysqlclient || warn "libmysqlclient not shown by ldconfig"
}

copy_home_files()
{
    log "Copy application files"

    SRC="${WORK_DIR}/homezlg"
    [ -d "$SRC" ] || err "$SRC not found"

    cp -af "$SRC"/. /home/zlg/

    find /home/zlg -type f -name "*.sh" -exec chmod +x {} \;
    chmod +x /home/zlg/tems 2>/dev/null || true
    chmod +x /home/zlg/lc_data 2>/dev/null || true
    chmod 755 /home/zlg/goose_middle
    chmod +x /home/zlg/root_start_services.sh 2>/dev/null || true
}

install_app_support()
{
    log "Install identity helpers and HTTPS support files"
    install -d -m 755 "$BASE_DIR/app/bin" /usr/local/lib/g3-https
    install -m 755 "$WORK_DIR/homezlg/modbus_tee_identity" "$BASE_DIR/app/bin/modbus_tee_identity"
    install -m 755 "$WORK_DIR/homezlg/app/tee/build-deploy/crypto_ta_client" "$BASE_DIR/app/bin/crypto_ta_client"
    local name
    for name in enable_https.sh https_config.py https_certificates.py pki_common.py crl_store.py; do
        install -m 644 "$BASE_DIR/app/script/$name" "/usr/local/lib/g3-https/$name"
    done
    chmod 755 /usr/local/lib/g3-https/enable_https.sh
    chmod 600 "$BASE_DIR/app/security_config.json"
}

config_crontab()
{
    log "Configure crontab"

    CRON_JOB="0 0 * * * /home/zlg/cleanup_zlog.sh"
    TMP_CRON="/tmp/em1000_crontab.tmp"

    crontab -l 2>/dev/null > "$TMP_CRON" || true

    if grep -Fq "$CRON_JOB" "$TMP_CRON"; then
        warn "crontab already exists"
    else
        echo "$CRON_JOB" >> "$TMP_CRON"
        crontab "$TMP_CRON"
        log "crontab added: $CRON_JOB"
    fi

    rm -f "$TMP_CRON"
}

install_services()
{
    log "Install systemd services"

    SERVICE_DIR="${WORK_DIR}/service"
    [ -d "$SERVICE_DIR" ] || err "$SERVICE_DIR not found"

    local service_file service_name security_config goose_was_active=${NVME_GOOSE_WAS_ACTIVE:-0}
    if systemctl is-active --quiet goose_middle.service; then
        goose_was_active=1
    fi
    for service_file in "$SERVICE_DIR"/*.service "$SERVICE_DIR"/*.timer; do
        [ -f "$service_file" ] || continue
        install -m 644 "$service_file" /etc/systemd/system/
    done

    install -d -m 755 /etc/systemd/system/python_app.service.d /etc/systemd/system/mysql.service.d
    security_config=$("$PYTHON_BIN" - "$SERVICE_DIR/python_app.service" "$BASE_DIR/app/security_config.json" <<'PY'
import shlex
import sys
from pathlib import Path
selected = sys.argv[2]
for line in Path(sys.argv[1]).read_text().splitlines():
    if line.strip().startswith('Environment='):
        for item in shlex.split(line.strip().split('=', 1)[1]):
            if item.startswith('SECURITY_CONFIG_FILE='):
                selected = item.split('=', 1)[1]
if not Path(selected).is_absolute() or any(c in selected for c in '\n\r"'):
    raise SystemExit('Invalid SECURITY_CONFIG_FILE in service template')
print(selected)
PY
    )
    if [ ! -f "$security_config" ]; then
        install -d -m 700 "$(dirname "$security_config")"
        install -m 600 "$BASE_DIR/app/security_config.json" "$security_config"
    fi
    chmod 600 "$security_config"
    cat > /etc/systemd/system/python_app.service.d/security-config.conf <<EOF
[Service]
Environment="SECURITY_CONFIG_FILE=$security_config"
EOF
    cat > /etc/systemd/system/mysql.service.d/datadir.conf <<EOF
[Unit]
RequiresMountsFor=
RequiresMountsFor=$MYSQL_DATADIR
[Service]
ExecStartPre=
ExecStartPre=/bin/rm -f /tmp/EM-1000.pid /tmp/mysql.sock /tmp/mysqld.pid
ExecStartPre=/bin/chmod 750 $MYSQL_DATADIR /var/log/mysql
EOF
    chown -R mysql:mysql "$MYSQL_DATADIR" /var/log/mysql

    systemctl daemon-reload

    # upgrade.sh is a triggered job, never a boot-time service.
    systemctl disable python_upgrade.service
    for service_name in mysql.service tems.service lc_data.service upgrade_status.service python_app.service doping.service; do
        systemctl enable "$service_name"
        systemctl restart "$service_name" || err "$service_name restart failed"
        sleep 2
        systemctl is-active --quiet "$service_name" || err "$service_name is not active"
    done

    if [ -s /etc/ssl/g3/g3.crt ] && [ -s /etc/ssl/g3/g3.key ]; then
        /usr/local/lib/g3-https/enable_https.sh --install-service
    else
        warn "HTTPS identity is not provisioned; support files/timer are installed, apply HTTPS after importing certificates"
    fi
    # Preserve the existing GOOSE activation choice; new devices need PKI first.
    if [ "$goose_was_active" = 1 ]; then
        systemctl restart goose_middle.service || err "goose_middle.service restart failed"
        systemctl is-active --quiet goose_middle.service || err "goose_middle.service is not active"
    else
        warn "GOOSE is not started automatically; import/apply its PKI before enabling it"
    fi
}

final_check()
{
    log "Final check"

    echo "------ node ------"
    export PATH="/home/zlg/node-v22.13.0-linux-arm64/bin:$PATH"
    node -v || true
    npm -v || true

    echo "------ python ------"
    "${VENV_DIR}/bin/python" --version || true
    "${VENV_DIR}/bin/pip" --version || true

    echo "------ mysql datadir ------"
    grep -E '^[[:space:]]*datadir[[:space:]]*=' /etc/my.cnf || true

    echo "------ mysql lib ------"
    ldconfig -p | grep libmysqlclient || true

    echo "------ mount ------"
    df -h | grep -E "Filesystem|nvme|/data|/$" || true

    echo "------ services failed ------"
    systemctl --no-pager --failed || true
}
fix_mysql_service()
{
    log "Fix MySQL service permissions"

    mkdir -p "$MYSQL_DATADIR" /var/log/mysql

    chown -R mysql:mysql "$MYSQL_DATADIR" /var/log/mysql

    chmod 750 "$MYSQL_DATADIR" /var/log/mysql

    systemctl daemon-reload

    systemctl restart mysql.service

    sleep 5

    if systemctl is-active --quiet mysql.service; then
        log "mysql.service started successfully"
    else
        warn "mysql.service failed"
        systemctl --no-pager -l status mysql.service || true
    fi
}
main()
{
    require_root
    check_basic
    create_zlgmcu_dir
    if [ "$ENABLE_ROOT_PASSWORD_LOGIN" = 1 ]; then
        enable_root_ssh
    fi
    unzip_config
    install_node
    install_web_runtime
    install_python_env
    install_compat_runtime

    prepare_nvme_if_exist
    install_mysql

    install_zlog
    config_ldconfig
    copy_home_files
    install_app_support
    config_crontab
    install_services

    final_check
    if [ "$CLEANUP_INSTALL_FILES" = 1 ]; then
        rm -f -- "$ZIP_FILE"
        rm -rf -- "$WORK_DIR"
        rm -f -- "$STAGING_DIR/.unpack-complete"
    else
        log "Extracted installation files retained: $WORK_DIR (temporary zip already released)"
    fi
}

main "$@"
