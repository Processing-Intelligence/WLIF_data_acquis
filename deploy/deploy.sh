#!/bin/bash
# ============================================================
# 追知工科智采平台 - 统一部署脚本
# 支持：全新安装 / 旧设备升级替换 / 环境检查 / 依赖冲突检测 / 回滚
# 用法：
#   bash deploy/deploy.sh              # 自动检测模式（有旧版本则升级，无则全新安装）
#   bash deploy/deploy.sh install      # 强制全新安装
#   bash deploy/deploy.sh upgrade      # 强制升级
#   bash deploy/deploy.sh check        # 仅检查环境，不安装
#   bash deploy/deploy.sh rollback     # 回滚到上一个备份
# ============================================================
set -e

# ============ 基础配置 ============
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
PROJECT_NAME="追知工科智采平台"
VERSION_FILE="$SCRIPT_DIR/VERSION"
TARGET_DIR="${TARGET_DIR:-$PROJECT_DIR}"  # 可通过环境变量指定安装目标目录
BACKUP_ROOT="$TARGET_DIR/../.zhuizhi_backups"
LOG_FILE="$SCRIPT_DIR/deploy_$(date +%Y%m%d_%H%M%S).log"
REQUIRED_PYTHON="3.10"
REQUIRED_DISK_MB=500
SERVICE_PORT=8021

# ============ 颜色输出 ============
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
NC='\033[0m'

log_info()    { echo -e "${GREEN}[INFO]${NC}  $*"; }
log_warn()    { echo -e "${YELLOW}[WARN]${NC}  $*"; }
log_error()   { echo -e "${RED}[ERROR]${NC} $*"; }
log_step()    { echo -e "\n${CYAN}========== $* ==========${NC}"; }
log_detail()  { echo -e "  ${BLUE}->${NC} $*"; }

# 同时输出到日志文件
exec > >(tee -a "$LOG_FILE") 2>&1

# ============ 工具函数 ============
command_exists() { command -v "$1" >/dev/null 2>&1; }

version_ge() {
    # 比较版本号 $1 >= $2
    printf '%s\n%s\n' "$2" "$1" | sort -V -C
}

get_installed_version() {
    if [ -f "$TARGET_DIR/deploy/VERSION" ]; then
        cat "$TARGET_DIR/deploy/VERSION" 2>/dev/null || echo "unknown"
    else
        echo "none"
    fi
}

get_new_version() {
    if [ -f "$VERSION_FILE" ]; then
        cat "$VERSION_FILE" 2>/dev/null || echo "dev"
    else
        echo "dev"
    fi
}

# ============ 环境检查 ============
check_os() {
    log_step "检查操作系统"
    if [ -f /etc/os-release ]; then
        . /etc/os-release
        log_detail "系统: $PRETTY_NAME"
        log_detail "架构: $(uname -m)"
        if [ "$ID" != "ubuntu" ] && [ "$ID" != "debian" ]; then
            log_warn "非 Ubuntu/Debian 系统，脚本可能需要调整"
        fi
    else
        log_warn "无法识别操作系统"
    fi
}

check_python() {
    log_step "检查 Python 环境"
    if ! command_exists python3; then
        log_error "未找到 python3，请先安装 Python $REQUIRED_PYTHON+"
        return 1
    fi
    PY_VER=$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
    log_detail "Python 版本: $PY_VER"
    if ! version_ge "$PY_VER" "$REQUIRED_PYTHON"; then
        log_error "Python 版本过低，需要 $REQUIRED_PYTHON+，当前 $PY_VER"
        return 1
    fi
    log_detail "Python 路径: $(which python3)"

    # 检查 pip
    if ! python3 -m pip --version >/dev/null 2>&1; then
        log_warn "未找到 pip，将尝试安装 python3-pip"
        NEED_PIP=1
    else
        log_detail "pip 版本: $(python3 -m pip --version | awk '{print $2}')"
    fi

    # 检查 venv 模块
    if ! python3 -c 'import venv' >/dev/null 2>&1; then
        log_warn "未找到 venv 模块，将尝试安装 python3-venv"
        NEED_VENV=1
    fi
    return 0
}

check_system_deps() {
    log_step "检查系统依赖"
    local missing=()
    for pkg in python3-dev build-essential; do
        if ! dpkg -s "$pkg" >/dev/null 2>&1; then
            missing+=("$pkg")
        fi
    done
    if [ ${#missing[@]} -gt 0 ]; then
        log_warn "缺少系统依赖: ${missing[*]}"
        NEED_SYSTEM_DEPS=1
    else
        log_detail "系统依赖完整"
    fi

    # 检查 snap7 系统库（python-snap7 在非 x86_64 架构可能需要）
    local arch
    arch=$(uname -m)
    if [ "$arch" != "x86_64" ]; then
        log_warn "当前架构为 $arch，python-snap7 可能需要手动编译安装 snap7 系统库"
        log_warn "参考: https://github.com/SCADA-LTS/snap7 编译安装"
    fi
}

check_port() {
    log_step "检查端口占用 ($SERVICE_PORT)"
    if command_exists lsof; then
        local pid
        pid=$(lsof -ti:$SERVICE_PORT 2>/dev/null || true)
        if [ -n "$pid" ]; then
            log_warn "端口 $SERVICE_PORT 被占用 (PID: $pid)"
            if [ "$MODE" = "upgrade" ]; then
                log_detail "升级模式下将自动停止旧服务"
            else
                log_warn "全新安装前请确保端口 $SERVICE_PORT 未被占用"
            fi
        else
            log_detail "端口 $SERVICE_PORT 空闲"
        fi
    else
        log_warn "未安装 lsof，跳过端口检查"
    fi
}

check_disk() {
    log_step "检查磁盘空间"
    local available_kb
    available_kb=$(df "$TARGET_DIR" 2>/dev/null | awk 'NR==2 {print $4}')
    if [ -n "$available_kb" ]; then
        local available_mb=$((available_kb / 1024))
        log_detail "可用空间: ${available_mb} MB"
        if [ "$available_mb" -lt "$REQUIRED_DISK_MB" ]; then
            log_error "磁盘空间不足，需要至少 ${REQUIRED_DISK_MB} MB"
            return 1
        fi
    else
        log_warn "无法获取磁盘空间信息"
    fi
}

check_dependency_conflicts() {
    log_step "检查 Python 依赖冲突"
    local venv_python="$TARGET_DIR/backend/venv/bin/python"

    if [ -x "$venv_python" ]; then
        log_detail "检测到已有虚拟环境，检查依赖版本..."
        local conflicts=0
        while IFS= read -r line; do
            # 跳过空行和注释
            [ -z "$line" ] && continue
            [[ "$line" =~ ^# ]] && continue
            local pkg_name
            pkg_name=$(echo "$line" | sed 's/[>=<].*//' | tr -d ' ')
            local required_ver
            required_ver=$(echo "$line" | grep -oP '[>=<]+\K.*' || echo "")
            if [ -n "$pkg_name" ]; then
                local installed_ver
                installed_ver=$("$venv_python" -m pip show "$pkg_name" 2>/dev/null | grep -i '^Version:' | awk '{print $2}' || echo "")
                if [ -n "$installed_ver" ] && [ -n "$required_ver" ]; then
                    if [ "$installed_ver" != "$required_ver" ]; then
                        log_warn "版本冲突: $pkg_name (要求 $required_ver, 已安装 $installed_ver)"
                        conflicts=1
                    fi
                fi
            fi
        done < "$PROJECT_DIR/backend/requirements.txt"
        if [ "$conflicts" = "0" ]; then
            log_detail "依赖版本无冲突"
        else
            log_warn "存在依赖版本冲突，升级时将重新安装依赖"
        fi
    else
        log_detail "无已有虚拟环境，跳过冲突检查"
    fi
}

run_env_check() {
    log_info "开始环境检查..."
    local all_ok=0
    check_os || all_ok=1
    check_python || all_ok=1
    check_system_deps
    check_port
    check_disk || all_ok=1
    check_dependency_conflicts

    if [ "$all_ok" = "1" ]; then
        log_error "环境检查未通过，请解决上述问题后重试"
        return 1
    fi
    log_info "环境检查通过"
    return 0
}

# ============ 旧版本检测与备份 ============
detect_old_version() {
    log_step "检测旧版本"
    local installed_ver
    installed_ver=$(get_installed_version)
    log_detail "已安装版本: $installed_ver"
    log_detail "新版本: $(get_new_version)"

    if [ "$installed_ver" = "none" ]; then
        log_detail "未检测到旧版本，将执行全新安装"
        MODE="install"
        return 0
    fi

    if [ "$installed_ver" = "$(get_new_version)" ]; then
        log_warn "已安装版本与新版本相同 ($installed_ver)"
        read -rp "是否仍要重新部署？(y/N): " confirm
        if [ "$confirm" != "y" ] && [ "$confirm" != "Y" ]; then
            log_info "用户取消部署"
            exit 0
        fi
    fi
    MODE="upgrade"
    log_info "检测到旧版本，将执行升级模式"
}

backup_old_version() {
    log_step "备份旧版本"
    local timestamp
    timestamp=$(date +%Y%m%d_%H%M%S)
    local backup_dir="$BACKUP_ROOT/backup_${timestamp}"
    mkdir -p "$backup_dir"

    # 备份程序（排除 venv 和 node_modules 以节省空间）
    log_detail "备份程序文件到: $backup_dir"
    if [ -d "$TARGET_DIR/backend" ]; then
        mkdir -p "$backup_dir/backend"
        cp -r "$TARGET_DIR/backend/app" "$backup_dir/backend/" 2>/dev/null || true
        cp "$TARGET_DIR/backend/requirements.txt" "$backup_dir/backend/" 2>/dev/null || true
        cp "$TARGET_DIR/backend/run.sh" "$backup_dir/backend/" 2>/dev/null || true
    fi
    if [ -d "$TARGET_DIR/frontend" ]; then
        mkdir -p "$backup_dir/frontend"
        cp -r "$TARGET_DIR/frontend/dist" "$backup_dir/frontend/" 2>/dev/null || true
        cp -r "$TARGET_DIR/frontend/src" "$backup_dir/frontend/" 2>/dev/null || true
        cp "$TARGET_DIR/frontend/package.json" "$backup_dir/frontend/" 2>/dev/null || true
    fi
    cp -r "$TARGET_DIR/deploy" "$backup_dir/" 2>/dev/null || true
    cp "$TARGET_DIR/README.md" "$backup_dir/" 2>/dev/null || true

    # 备份数据（数据库）
    if [ -d "$TARGET_DIR/backend/data" ]; then
        log_detail "备份数据库..."
        cp -r "$TARGET_DIR/backend/data" "$backup_dir/backend/data" 2>/dev/null || true
    fi

    # 记录备份信息
    cat > "$backup_dir/BACKUP_INFO.txt" <<EOF
备份时间: $(date '+%Y-%m-%d %H:%M:%S')
原版本: $(get_installed_version)
备份目录: $backup_dir
原路径: $TARGET_DIR
EOF

    # 记录最新备份路径，用于回滚
    echo "$backup_dir" > "$BACKUP_ROOT/.last_backup"

    local backup_size
    backup_size=$(du -sh "$backup_dir" 2>/dev/null | awk '{print $1}')
    log_info "备份完成 (大小: $backup_size)"
    echo "$backup_dir"
}

# ============ 安装/升级核心逻辑 ============
install_system_deps() {
    if [ "$NEED_SYSTEM_DEPS" = "1" ] || [ "$NEED_PIP" = "1" ] || [ "$NEED_VENV" = "1" ]; then
        log_step "安装系统依赖"
        if ! command_exists apt-get; then
            log_error "未找到 apt-get，无法自动安装系统依赖，请手动安装"
            return 1
        fi
        log_detail "更新软件源..."
        sudo apt-get update -qq || log_warn "apt-get update 失败，继续尝试安装"
        local deps="python3 python3-pip python3-venv python3-dev build-essential"
        log_detail "安装: $deps"
        sudo apt-get install -y -qq $deps || {
            log_error "系统依赖安装失败"
            return 1
        }
        log_info "系统依赖安装完成"
    fi
}

setup_python_venv() {
    log_step "配置 Python 虚拟环境"
    local venv_dir="$TARGET_DIR/backend/venv"

    if [ "$MODE" = "upgrade" ] && [ -d "$venv_dir" ]; then
        log_detail "升级模式：检测已有 venv，验证完整性..."
        if [ -x "$venv_dir/bin/python" ]; then
            log_detail "venv 可用，将复用并更新依赖"
        else
            log_warn "venv 损坏，将重建"
            rm -rf "$venv_dir"
        fi
    fi

    if [ ! -d "$venv_dir" ]; then
        log_detail "创建虚拟环境..."
        python3 -m venv "$venv_dir" || {
            log_error "创建虚拟环境失败"
            return 1
        }
    fi

    local venv_python="$venv_dir/bin/python"
    log_detail "升级 pip 并安装 setuptools（<81，兼容 pkg_resources）..."
    "$venv_python" -m pip install --upgrade pip "setuptools<81" -q -i https://pypi.tuna.tsinghua.edu.cn/simple || \
        "$venv_python" -m pip install --upgrade pip "setuptools<81" -q || log_warn "pip/setuptools 升级失败，继续"

    log_detail "安装 Python 依赖..."
    "$venv_python" -m pip install -r "$TARGET_DIR/backend/requirements.txt" \
        -i https://pypi.tuna.tsinghua.edu.cn/simple || {
        log_warn "清华源安装失败，尝试官方源..."
        "$venv_python" -m pip install -r "$TARGET_DIR/backend/requirements.txt" || {
            log_error "Python 依赖安装失败"
            return 1
        }
    }
    log_info "Python 依赖安装完成"
}

copy_program_files() {
    log_step "部署程序文件"
    # 如果目标目录就是源目录（原地部署），跳过复制
    if [ "$TARGET_DIR" = "$PROJECT_DIR" ]; then
        log_detail "目标目录即源目录，跳过文件复制"
        return 0
    fi

    # 升级模式：保留 data 目录，替换程序文件
    if [ "$MODE" = "upgrade" ]; then
        log_detail "升级模式：保留数据，替换程序文件"
        # 临时保存数据
        if [ -d "$TARGET_DIR/backend/data" ]; then
            mv "$TARGET_DIR/backend/data" /tmp/zhuizhi_data_backup_$$
        fi
        # 复制新程序（排除数据目录和 venv）
        rsync -a --delete \
            --exclude 'backend/venv' \
            --exclude 'backend/data' \
            --exclude 'frontend/node_modules' \
            --exclude 'deploy/pids' \
            "$PROJECT_DIR/" "$TARGET_DIR/" || {
            log_error "程序文件复制失败"
            return 1
        }
        # 恢复数据
        if [ -d "/tmp/zhuizhi_data_backup_$$" ]; then
            mkdir -p "$TARGET_DIR/backend"
            mv /tmp/zhuizhi_data_backup_$$ "$TARGET_DIR/backend/data"
        fi
    else
        log_detail "全新安装：复制全部程序文件"
        mkdir -p "$TARGET_DIR"
        rsync -a \
            --exclude 'backend/venv' \
            --exclude 'backend/data' \
            --exclude 'frontend/node_modules' \
            --exclude 'deploy/pids' \
            --exclude '.git' \
            "$PROJECT_DIR/" "$TARGET_DIR/" || {
            log_error "程序文件复制失败"
            return 1
        }
    fi
    log_info "程序文件部署完成"
}

init_database() {
    log_step "初始化/升级数据库"
    local venv_python="$TARGET_DIR/backend/venv/bin/python"
    cd "$TARGET_DIR/backend"
    mkdir -p data
    "$venv_python" -c "from app.database import init_db; init_db()" || {
        log_error "数据库初始化失败"
        return 1
    }
    log_info "数据库初始化/升级完成"
}

# ============ 服务管理 ============
stop_service() {
    log_step "停止旧服务"
    if [ -f "$TARGET_DIR/deploy/pids/backend.pid" ]; then
        local pid
        pid=$(cat "$TARGET_DIR/deploy/pids/backend.pid" 2>/dev/null)
        if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
            log_detail "停止进程 PID: $pid"
            kill "$pid" 2>/dev/null || true
            sleep 2
            kill -9 "$pid" 2>/dev/null || true
        fi
        rm -f "$TARGET_DIR/deploy/pids/backend.pid"
    fi
    # 清理可能残留的进程
    pkill -f "uvicorn app.main:app" 2>/dev/null || true
    sleep 1
    log_detail "旧服务已停止"
}

start_service() {
    log_step "启动服务"
    cd "$TARGET_DIR"
    if bash deploy/start.sh; then
        log_info "服务启动成功"
        return 0
    else
        log_error "服务启动失败，查看日志: $TARGET_DIR/deploy/pids/backend.log"
        return 1
    fi
}

verify_service() {
    log_step "验证服务"
    local max_wait=15
    local waited=0
    while [ "$waited" -lt "$max_wait" ]; do
        if curl -sf "http://127.0.0.1:$SERVICE_PORT/api/health" >/dev/null 2>&1; then
            local health
            health=$(curl -sf "http://127.0.0.1:$SERVICE_PORT/api/health" 2>/dev/null || echo "{}")
            log_detail "健康检查: $health"
            log_info "服务验证通过，访问地址: http://localhost:$SERVICE_PORT/dashboard"
            return 0
        fi
        sleep 1
        waited=$((waited + 1))
    done
    log_error "服务验证超时（${max_wait}s），请检查日志"
    return 1
}

# ============ 回滚 ============
rollback() {
    log_step "执行回滚"
    if [ ! -f "$BACKUP_ROOT/.last_backup" ]; then
        log_error "未找到备份记录，无法回滚"
        return 1
    fi
    local backup_dir
    backup_dir=$(cat "$BACKUP_ROOT/.last_backup")
    if [ ! -d "$backup_dir" ]; then
        log_error "备份目录不存在: $backup_dir"
        return 1
    fi
    log_detail "从备份恢复: $backup_dir"

    stop_service

    log_detail "恢复程序文件..."
    rsync -a --delete \
        --exclude 'backend/venv' \
        "$backup_dir/" "$TARGET_DIR/" || {
        log_error "恢复失败"
        return 1
    }

    # venv 可能需要重建
    if [ ! -x "$TARGET_DIR/backend/venv/bin/python" ]; then
        log_warn "venv 不在备份中，重建虚拟环境..."
        setup_python_venv
    fi

    start_service
    verify_service
    log_info "回滚完成"
}

# ============ 主流程 ============
MODE=""
NEED_SYSTEM_DEPS=0
NEED_PIP=0
NEED_VENV=0

main() {
    local action="${1:-auto}"

    echo -e "${CYAN}"
    echo "============================================================"
    echo "  $PROJECT_NAME 部署工具"
    echo "  版本: $(get_new_version)"
    echo "  目标目录: $TARGET_DIR"
    echo "  日志文件: $LOG_FILE"
    echo "============================================================"
    echo -e "${NC}"

    case "$action" in
        check)
            run_env_check
            log_info "环境检查完成，未执行安装"
            exit 0
            ;;
        rollback)
            rollback
            exit $?
            ;;
        install)
            MODE="install"
            ;;
        upgrade)
            MODE="upgrade"
            ;;
        auto)
            detect_old_version
            ;;
        *)
            log_error "未知操作: $action"
            echo "用法: bash deploy/deploy.sh [install|upgrade|check|rollback]"
            exit 1
            ;;
    esac

    # 1. 环境检查
    run_env_check || exit 1

    # 2. 安装系统依赖（如有需要）
    install_system_deps || exit 1

    # 3. 升级模式：停止旧服务 + 备份
    if [ "$MODE" = "upgrade" ]; then
        stop_service
        BACKUP_DIR=$(backup_old_version)
        log_info "备份位置: $BACKUP_DIR"
    fi

    # 4. 复制程序文件
    copy_program_files || exit 1

    # 5. 配置 Python 环境
    setup_python_venv || exit 1

    # 6. 初始化/升级数据库
    init_database || exit 1

    # 7. 启动服务
    start_service || exit 1

    # 8. 验证
    if verify_service; then
        echo -e "\n${GREEN}============================================================${NC}"
        echo -e "${GREEN}  部署成功！${NC}"
        echo -e "${GREEN}  版本: $(get_new_version)${NC}"
        echo -e "${GREEN}  访问: http://localhost:$SERVICE_PORT/dashboard${NC}"
        echo -e "${GREEN}  账号: admin / admin123${NC}"
        if [ "$MODE" = "upgrade" ]; then
            echo -e "${YELLOW}  旧版本备份: $BACKUP_DIR${NC}"
            echo -e "${YELLOW}  如需回滚: bash deploy/deploy.sh rollback${NC}"
        fi
        echo -e "${GREEN}============================================================${NC}"
    else
        log_error "部署完成但服务验证失败，请检查日志"
        if [ "$MODE" = "upgrade" ]; then
            log_warn "可执行回滚: bash deploy/deploy.sh rollback"
        fi
        exit 1
    fi
}

main "$@"
