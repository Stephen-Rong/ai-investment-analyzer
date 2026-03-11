#!/bin/bash

# 统一投资助理系统停止脚本
# 停止股票Agent服务和可转债API服务

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"

echo "=========================================="
echo "统一投资助理系统停止脚本"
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
        log_info "端口 $port 被占用 ($service_name)"
        return 0
    else
        log_info "端口 $port 未占用 ($service_name)"
        return 1
    fi
}

# 通过PID停止服务
stop_service_by_pid() {
    local service_name=$1
    local pid_file=$2
    
    if [ -f "$pid_file" ]; then
        local pid=$(cat "$pid_file" 2>/dev/null)
        
        if [ -n "$pid" ] && ps -p $pid > /dev/null 2>&1; then
            log_info "停止 $service_name (PID: $pid)..."
            
            # 发送SIGTERM信号
            kill -TERM $pid 2>/dev/null
            
            # 等待进程结束
            local timeout=10
            local count=0
            
            while ps -p $pid > /dev/null 2>&1 && [ $count -lt $timeout ]; do
                sleep 1
                count=$((count + 1))
            done
            
            # 如果进程还在，发送SIGKILL
            if ps -p $pid > /dev/null 2>&1; then
                log_warning "$service_name 未正常停止，强制终止..."
                kill -KILL $pid 2>/dev/null
                sleep 1
            fi
            
            # 移除PID文件
            rm -f "$pid_file"
            
            if ps -p $pid > /dev/null 2>&1; then
                log_error "无法停止 $service_name (PID: $pid)"
                return 1
            else
                log_success "$service_name 已停止"
                return 0
            fi
        else
            log_warning "$service_name PID文件存在但进程未运行"
            rm -f "$pid_file"
            return 0
        fi
    else
        log_info "$service_name PID文件不存在"
        return 0
    fi
}

# 通过端口停止服务
stop_service_by_port() {
    local port=$1
    local service_name=$2
    
    if check_port $port "$service_name"; then
        log_info "通过端口停止 $service_name (端口: $port)..."
        
        # 查找监听该端口的进程
        local pids=$(lsof -ti:$port 2>/dev/null)
        
        if [ -n "$pids" ]; then
            for pid in $pids; do
                log_info "停止进程 (PID: $pid)..."
                kill -TERM $pid 2>/dev/null
            done
            
            # 等待进程结束
            local timeout=10
            local count=0
            
            while check_port $port "$service_name" && [ $count -lt $timeout ]; do
                sleep 1
                count=$((count + 1))
            done
            
            # 强制终止仍在运行的进程
            if check_port $port "$service_name"; then
                log_warning "$service_name 未正常停止，强制终止..."
                local pids=$(lsof -ti:$port 2>/dev/null)
                for pid in $pids; do
                    kill -KILL $pid 2>/dev/null
                done
                sleep 1
            fi
            
            if check_port $port "$service_name"; then
                log_error "无法停止 $service_name (端口: $port)"
                return 1
            else
                log_success "$service_name 已停止"
                return 0
            fi
        else
            log_info "$service_name 无进程监听端口 $port"
            return 0
        fi
    else
        log_info "$service_name 未运行"
        return 0
    fi
}

# 停止可转债API服务
stop_convertible_bond_api() {
    local service_name="可转债API服务"
    local service_dir="$PROJECT_ROOT/services/convertible-bond-api"
    local port=8082  # Changed from 8080 to avoid conflict with WeChat
    
    log_info "停止 $service_name..."
    
    # 首先尝试通过PID停止
    local pid_file="$service_dir/service.pid"
    stop_service_by_pid "$service_name" "$pid_file"
    local pid_stop_result=$?
    
    # 如果PID停止失败或服务仍在运行，尝试通过端口停止
    sleep 1
    if check_port $port "$service_name"; then
        log_warning "$service_name 仍在运行，尝试通过端口停止..."
        stop_service_by_port $port "$service_name"
        local port_stop_result=$?
        
        if [ $port_stop_result -eq 0 ]; then
            log_success "$service_name 已停止"
            return 0
        else
            log_error "$service_name 停止失败"
            return 1
        fi
    else
        if [ $pid_stop_result -eq 0 ]; then
            log_success "$service_name 已停止"
        else
            log_info "$service_name 未运行"
        fi
        return 0
    fi
}

# 停止股票Agent服务
stop_stock_agent() {
    local service_name="股票Agent服务"
    local service_dir="$PROJECT_ROOT/services/stock-agent"
    local port=8081
    
    log_info "停止 $service_name..."
    
    # 首先尝试通过PID停止
    local pid_file="$service_dir/service.pid"
    stop_service_by_pid "$service_name" "$pid_file"
    local pid_stop_result=$?
    
    # 如果PID停止失败或服务仍在运行，尝试通过端口停止
    sleep 1
    if check_port $port "$service_name"; then
        log_warning "$service_name 仍在运行，尝试通过端口停止..."
        stop_service_by_port $port "$service_name"
        local port_stop_result=$?
        
        if [ $port_stop_result -eq 0 ]; then
            log_success "$service_name 已停止"
            return 0
        else
            log_error "$service_name 停止失败"
            return 1
        fi
    else
        if [ $pid_stop_result -eq 0 ]; then
            log_success "$service_name 已停止"
        else
            log_info "$service_name 未运行"
        fi
        return 0
    fi
}

# 清理临时文件
cleanup_temp_files() {
    log_info "清理临时文件..."
    
    # 清理服务目录中的临时文件
    local services=("convertible-bond-api" "stock-agent")
    
    for service in "${services[@]}"; do
        local service_dir="$PROJECT_ROOT/services/$service"
        
        if [ -d "$service_dir" ]; then
            # 移除PID文件
            rm -f "$service_dir/service.pid"
            
            # 移除其他可能的临时文件
            find "$service_dir" -name "*.pyc" -delete 2>/dev/null || true
            find "$service_dir" -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true
            find "$service_dir" -name ".coverage" -delete 2>/dev/null || true
            find "$service_dir" -name ".pytest_cache" -type d -exec rm -rf {} + 2>/dev/null || true
            
            log_info "清理 $service 临时文件"
        fi
    done
    
    # 清理部署目录中的临时文件
    rm -f "$PROJECT_ROOT/deploy/*.pid" 2>/dev/null || true
    rm -f "$PROJECT_ROOT/deploy/*.log" 2>/dev/null || true
    
    log_success "临时文件清理完成"
}

# 显示服务状态
show_status() {
    echo ""
    echo "=========================================="
    echo "服务状态"
    echo "=========================================="
    
    # 可转债API服务状态
    if check_port 8082 "可转债API服务"; then
        echo -e "可转债API服务 (端口 8080): ${RED}仍在运行${NC}"
        
        # 显示进程信息
        local pids=$(lsof -ti:8082 2>/dev/null)
        if [ -n "$pids" ]; then
            echo "  运行进程PID: $pids"
        fi
    else
        echo -e "可转债API服务 (端口 8082): ${GREEN}已停止${NC}"
    fi
    
    # 股票Agent服务状态
    if check_port 8081 "股票Agent服务"; then
        echo -e "股票Agent服务 (端口 8081): ${RED}仍在运行${NC}"
        
        # 显示进程信息
        local pids=$(lsof -ti:8081 2>/dev/null)
        if [ -n "$pids" ]; then
            echo "  运行进程PID: $pids"
        fi
    else
        echo -e "股票Agent服务 (端口 8081): ${GREEN}已停止${NC}"
    fi
    
    echo ""
}

# 强制停止所有相关进程
force_stop_all() {
    log_warning "强制停止所有相关进程..."
    
    local ports=(8082 8081)  # 8082 for convertible bond API, 8081 for stock agent
    local stopped_any=false
    
    for port in "${ports[@]}"; do
        if check_port $port "端口 $port"; then
            local pids=$(lsof -ti:$port 2>/dev/null)
            if [ -n "$pids" ]; then
                log_info "强制停止端口 $port 的进程: $pids"
                kill -KILL $pids 2>/dev/null || true
                stopped_any=true
            fi
        fi
    done
    
    if $stopped_any; then
        sleep 1
        log_success "强制停止完成"
    else
        log_info "没有需要强制停止的进程"
    fi
}

# 主函数
main() {
    local force_stop=false
    
    # 解析命令行参数
    while [[ $# -gt 0 ]]; do
        case $1 in
            --help|-h)
                echo "统一投资助理系统停止脚本"
                echo "用法: $0 [选项]"
                echo ""
                echo "选项:"
                echo "  -h, --help     显示帮助信息"
                echo "  --force        强制停止所有相关进程"
                echo "  --clean        停止后清理临时文件"
                exit 0
                ;;
            --force)
                force_stop=true
                shift
                ;;
            --clean)
                CLEANUP=true
                shift
                ;;
            *)
                log_error "未知参数: $1"
                exit 1
                ;;
        esac
    done
    
    log_info "开始停止统一投资助理系统"
    
    # 显示当前状态
    log_info "当前服务状态:"
    show_status
    
    # 停止服务
    log_info "停止服务..."
    
    # 停止可转债API服务
    stop_convertible_bond_api
    local cb_stop_result=$?
    
    # 停止股票Agent服务
    stop_stock_agent
    local sa_stop_result=$?
    
    # 如果设置了强制停止且仍有服务在运行
    if $force_stop; then
        force_stop_all
    fi
    
    # 清理临时文件
    if [ "$CLEANUP" = true ]; then
        cleanup_temp_files
    fi
    
    # 显示最终状态
    echo ""
    log_info "最终服务状态:"
    show_status
    
    # 汇总结果
    if [ $cb_stop_result -eq 0 ] && [ $sa_stop_result -eq 0 ]; then
        log_success "所有服务已停止"
        echo ""
        echo "=========================================="
        echo "停止完成！"
        echo "所有服务已成功停止。"
        echo "使用 ./start_services.sh 重新启动服务。"
        echo "=========================================="
        exit 0
    else
        log_warning "部分服务停止过程中出现问题"
        echo ""
        echo "=========================================="
        echo "停止完成（但有警告）"
        echo "部分服务可能未能正常停止。"
        echo "如需强制停止，请使用: $0 --force"
        echo "=========================================="
        exit 1
    fi
}

# 运行主函数
main "$@"