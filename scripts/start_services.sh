#!/bin/bash

# 统一投资助理系统启动脚本
# 启动股票Agent服务和可转债API服务

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"

echo "=========================================="
echo "统一投资助理系统启动脚本"
echo "=========================================="
echo "项目根目录: $PROJECT_ROOT"
echo "开始时间: $(date)"
echo ""

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# 日志函数
log_info() {
    echo -e "${BLUE}[INFO]${NC} $(date '+%Y-%m-%d %H:%M:%S') - $1"
}

log_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $(date '+%Y-%m-%d %H:%M:%S') - $1"
}

log_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $(date '+%Y-%m-%d %H:%M:%S') - $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $(date '+%Y-%m-%d %H:%M:%S') - $1"
}

# 检查端口是否被占用
check_port() {
    local port=$1
    local service_name=$2
    
    if lsof -Pi :$port -sTCP:LISTEN -t >/dev/null 2>&1; then
        log_warning "端口 $port 已被占用 ($service_name)"
        return 1
    else
        log_info "端口 $port 可用 ($service_name)"
        return 0
    fi
}

# 检查Python环境
check_python() {
    log_info "检查Python环境..."
    
    if command -v python3 &> /dev/null; then
        local python_version=$(python3 --version | awk '{print $2}')
        log_info "Python版本: $python_version"
        
        # 检查Python版本是否>=3.9
        local major=$(echo $python_version | cut -d. -f1)
        local minor=$(echo $python_version | cut -d. -f2)
        
        if [ "$major" -lt 3 ] || ([ "$major" -eq 3 ] && [ "$minor" -lt 9 ]); then
            log_error "Python版本过低 (需要>=3.9，当前: $python_version)"
            return 1
        fi
        
        return 0
    else
        log_error "Python3未安装"
        return 1
    fi
}

# 检查虚拟环境
check_venv() {
    log_info "检查Python虚拟环境..."
    
    if [ -d "$PROJECT_ROOT/venv" ]; then
        log_info "虚拟环境存在: $PROJECT_ROOT/venv"
        
        # 检查是否已激活
        if [ -n "$VIRTUAL_ENV" ]; then
            log_success "虚拟环境已激活: $VIRTUAL_ENV"
            return 0
        else
            log_warning "虚拟环境存在但未激活"
            log_info "尝试激活虚拟环境..."
            
            if [ -f "$PROJECT_ROOT/venv/bin/activate" ]; then
                source "$PROJECT_ROOT/venv/bin/activate"
                log_success "虚拟环境已激活"
                return 0
            else
                log_error "虚拟环境激活文件不存在"
                return 1
            fi
        fi
    else
        log_warning "虚拟环境不存在"
        return 1
    fi
}

# 检查依赖
check_dependencies() {
    log_info "检查服务依赖..."
    
    local missing_deps=()
    
    # 检查股票Agent服务依赖
    if [ -f "$PROJECT_ROOT/services/stock-agent/requirements.txt" ]; then
        log_info "检查股票Agent服务依赖..."
        # 这里可以添加具体的依赖检查逻辑
    else
        log_warning "股票Agent服务requirements.txt不存在"
    fi
    
    # 检查可转债API服务依赖
    if [ -f "$PROJECT_ROOT/services/convertible-bond-api/requirements.txt" ]; then
        log_info "检查可转债API服务依赖..."
        # 这里可以添加具体的依赖检查逻辑
    else
        log_warning "可转债API服务requirements.txt不存在"
    fi
    
    if [ ${#missing_deps[@]} -eq 0 ]; then
        log_success "依赖检查完成"
        return 0
    else
        log_error "缺少依赖: ${missing_deps[*]}"
        return 1
    fi
}

# 启动可转债API服务
start_convertible_bond_api() {
    local service_dir="$PROJECT_ROOT/services/convertible-bond-api"
    local port=8082  # Changed from 8080 to avoid conflict with WeChat
    
    log_info "启动可转债API服务 (端口: $port)..."
    
    if [ ! -d "$service_dir" ]; then
        log_error "可转债API服务目录不存在: $service_dir"
        return 1
    fi
    
    check_port $port "可转债API服务" || return 1
    
    cd "$service_dir"
    
    # 检查主文件
    local main_file=""
    if [ -f "app/main_minimal.py" ]; then
        main_file="app.main_minimal:app"
        log_info "使用精简版主文件: app/main_minimal.py"
    elif [ -f "app/main.py" ]; then
        main_file="app.main:app"
        log_info "使用标准主文件: app/main.py"
    elif [ -f "main.py" ]; then
        main_file="main:app"
        log_info "使用根目录主文件: main.py"
    else
        log_error "未找到可启动的主文件"
        return 1
    fi
    
    # 启动服务（后台运行）
    log_info "启动命令: uvicorn $main_file --host 0.0.0.0 --port $port"
    
    # 创建日志目录
    mkdir -p logs
    
    # 启动服务
    nohup uvicorn $main_file --host 0.0.0.0 --port $port > logs/service.log 2>&1 &
    local pid=$!
    
    # 保存PID
    echo $pid > "$service_dir/service.pid"
    
    # 等待服务启动
    log_info "等待服务启动..."
    sleep 3
    
    # 检查服务是否运行
    if check_port $port "可转债API服务"; then
        log_error "服务启动失败，端口 $port 未被占用"
        return 1
    fi
    
    # 检查健康端点
    local health_check_url="http://localhost:$port/health"
    local max_retries=10
    local retry_count=0
    
    while [ $retry_count -lt $max_retries ]; do
        if curl -s -f "$health_check_url" > /dev/null 2>&1; then
            log_success "可转债API服务启动成功 (PID: $pid, 端口: $port)"
            return 0
        fi
        
        retry_count=$((retry_count + 1))
        log_info "等待服务就绪... ($retry_count/$max_retries)"
        sleep 2
    done
    
    log_error "可转债API服务健康检查失败"
    return 1
}

# 启动股票Agent服务
start_stock_agent() {
    local service_dir="$PROJECT_ROOT/services/stock-agent"
    local port=8081
    
    log_info "启动股票Agent服务 (端口: $port)..."
    
    if [ ! -d "$service_dir" ]; then
        log_error "股票Agent服务目录不存在: $service_dir"
        return 1
    fi
    
    check_port $port "股票Agent服务" || return 1
    
    cd "$service_dir"
    
    # 检查主文件
    local main_file=""
    if [ -f "main.py" ]; then
        main_file="main:app"
        log_info "使用主文件: main.py"
    elif [ -f "app/main.py" ]; then
        main_file="app.main:app"
        log_info "使用主文件: app/main.py"
    else
        log_error "未找到可启动的主文件"
        return 1
    fi
    
    # 启动服务（后台运行）
    log_info "启动命令: uvicorn $main_file --host 0.0.0.0 --port $port"
    
    # 创建日志目录
    mkdir -p logs
    
    # 启动服务
    nohup uvicorn $main_file --host 0.0.0.0 --port $port > logs/service.log 2>&1 &
    local pid=$!
    
    # 保存PID
    echo $pid > "$service_dir/service.pid"
    
    # 等待服务启动
    log_info "等待服务启动..."
    sleep 3
    
    # 检查服务是否运行
    if check_port $port "股票Agent服务"; then
        log_error "服务启动失败，端口 $port 未被占用"
        return 1
    fi
    
    # 检查健康端点
    local health_check_url="http://localhost:$port/api/stock-agents/health"
    local max_retries=10
    local retry_count=0
    
    while [ $retry_count -lt $max_retries ]; do
        if curl -s -f "$health_check_url" > /dev/null 2>&1; then
            log_success "股票Agent服务启动成功 (PID: $pid, 端口: $port)"
            return 0
        fi
        
        retry_count=$((retry_count + 1))
        log_info "等待服务就绪... ($retry_count/$max_retries)"
        sleep 2
    done
    
    log_error "股票Agent服务健康检查失败"
    return 1
}

# 服务健康检查
health_check() {
    log_info "执行服务健康检查..."
    
    local services_healthy=true
    
    # 检查可转债API服务
    local cb_health_url="http://localhost:8082/health"
    if curl -s -f "$cb_health_url" > /dev/null 2>&1; then
        log_success "可转债API服务健康检查通过"
    else
        log_error "可转债API服务健康检查失败"
        services_healthy=false
    fi
    
    # 检查股票Agent服务
    local sa_health_url="http://localhost:8081/api/stock-agents/health"
    if curl -s -f "$sa_health_url" > /dev/null 2>&1; then
        log_success "股票Agent服务健康检查通过"
    else
        log_error "股票Agent服务健康检查失败"
        services_healthy=false
    fi
    
    if $services_healthy; then
        log_success "所有服务健康检查通过"
        return 0
    else
        log_error "部分服务健康检查失败"
        return 1
    fi
}

# 显示服务状态
show_status() {
    echo ""
    echo "=========================================="
    echo "服务状态"
    echo "=========================================="
    
    # 可转债API服务状态
    if lsof -Pi :8082 -sTCP:LISTEN -t >/dev/null 2>&1; then
        echo -e "可转债API服务 (端口 8082): ${GREEN}运行中${NC}"
        if [ -f "$PROJECT_ROOT/services/convertible-bond-api/service.pid" ]; then
            local pid=$(cat "$PROJECT_ROOT/services/convertible-bond-api/service.pid" 2>/dev/null)
            echo "  PID: $pid"
        fi
    else
        echo -e "可转债API服务 (端口 8082): ${RED}未运行${NC}"
    fi
    
    # 股票Agent服务状态
    if lsof -Pi :8081 -sTCP:LISTEN -t >/dev/null 2>&1; then
        echo -e "股票Agent服务 (端口 8081): ${GREEN}运行中${NC}"
        if [ -f "$PROJECT_ROOT/services/stock-agent/service.pid" ]; then
            local pid=$(cat "$PROJECT_ROOT/services/stock-agent/service.pid" 2>/dev/null)
            echo "  PID: $pid"
        fi
    else
        echo -e "股票Agent服务 (端口 8081): ${RED}未运行${NC}"
    fi
    
    echo ""
    echo "Web前端 (端口 80):"
    if lsof -Pi :80 -sTCP:LISTEN -t >/dev/null 2>&1; then
        echo -e "  状态: ${GREEN}运行中${NC}"
        echo "  地址: http://localhost"
    else
        echo -e "  状态: ${YELLOW}未运行${NC}"
    fi
    
    echo ""
    echo "API端点:"
    echo "  可转债API服务: http://localhost:8082/api/docs"
    echo "  股票Agent服务: http://localhost:8081/api/docs"
    echo ""
    echo "健康检查:"
    echo "  curl http://localhost:8082/health"
    echo "  curl http://localhost:8081/api/stock-agents/health"
}

# 主函数
main() {
    log_info "开始启动统一投资助理系统"
    
    # 前置检查
    log_info "执行前置检查..."
    
    check_python || {
        log_error "Python环境检查失败"
        exit 1
    }
    
    check_venv || {
        log_warning "虚拟环境检查失败，使用系统Python环境..."
    }
    
    check_dependencies || {
        log_warning "依赖检查失败，继续启动..."
    }
    
    # 端口检查
    log_info "检查端口可用性..."
    check_port 8082 "可转债API服务" || exit 1
    check_port 8081 "股票Agent服务" || exit 1
    
    # 启动服务
    log_info "启动服务..."
    
    # 启动可转债API服务
    start_convertible_bond_api
    local cb_start_result=$?
    
    # 启动股票Agent服务
    start_stock_agent
    local sa_start_result=$?
    
    # 健康检查
    if [ $cb_start_result -eq 0 ] && [ $sa_start_result -eq 0 ]; then
        log_info "等待服务完全启动..."
        sleep 5
        
        health_check
        local health_result=$?
        
        if [ $health_result -eq 0 ]; then
            log_success "所有服务启动成功"
        else
            log_warning "服务启动完成，但健康检查失败"
        fi
    else
        log_error "服务启动失败"
        exit 1
    fi
    
    # 显示状态
    show_status
    
    log_info "启动脚本完成"
    echo ""
    echo "=========================================="
    echo "启动完成！"
    echo "请访问以上API端点进行测试。"
    echo "使用 ./stop_services.sh 停止所有服务。"
    echo "=========================================="
}

# 解析命令行参数
while [[ $# -gt 0 ]]; do
    case $1 in
        --help|-h)
            echo "统一投资助理系统启动脚本"
            echo "用法: $0 [选项]"
            echo ""
            echo "选项:"
            echo "  -h, --help     显示帮助信息"
            echo "  --skip-checks  跳过前置检查"
            echo "  --debug        启用调试模式"
            exit 0
            ;;
        --skip-checks)
            SKIP_CHECKS=true
            shift
            ;;
        --debug)
            set -x
            shift
            ;;
        *)
            log_error "未知参数: $1"
            exit 1
            ;;
    esac
done

# 运行主函数
main "$@"