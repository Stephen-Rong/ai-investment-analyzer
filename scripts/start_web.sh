#!/bin/bash

# 统一前端启动脚本
# 启动Web前端服务 (端口80)

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
WEB_DIR="$PROJECT_ROOT/web"

echo "=========================================="
echo "统一投资助理系统 - Web前端启动"
echo "=========================================="

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

log_info() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

log_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# 检查端口80是否可用
check_port() {
    if lsof -Pi :80 -sTCP:LISTEN -t >/dev/null 2>&1; then
        return 1
    else
        return 0
    fi
}

# 检查web目录
if [ ! -d "$WEB_DIR" ]; then
    log_error "Web目录不存在: $WEB_DIR"
    exit 1
fi

if [ ! -f "$WEB_DIR/index.html" ]; then
    log_error "index.html 不存在"
    exit 1
fi

# 检查端口
if ! check_port; then
    log_error "端口80已被占用"
    log_info "请先停止占用端口80的服务"
    lsof -Pi :80 -sTCP:LISTEN
    exit 1
fi

# 启动前端服务
cd "$WEB_DIR"
log_info "启动Web前端服务..."
log_info "目录: $WEB_DIR"
log_info "端口: 80"

# 使用Python http.server
nohup python3 -m http.server 80 > "$PROJECT_ROOT/logs/web_frontend.log" 2>&1 &
PID=$!

# 保存PID
echo $PID > "$PROJECT_ROOT/logs/web_frontend.pid"

# 等待启动
sleep 2

# 检查是否成功
if check_port; then
    log_error "服务启动失败"
    exit 1
fi

log_success "Web前端服务已启动 (PID: $PID)"
echo ""
echo "=========================================="
echo "访问地址:"
echo "  http://localhost"
echo ""
echo "停止服务:"
echo "  kill $PID"
echo "  或运行: ./stop_services.sh"
echo "=========================================="