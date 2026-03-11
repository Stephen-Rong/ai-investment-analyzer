#!/bin/bash

# AI Investment Analyzer - 环境初始化脚本

set -e

echo "=========================================="
echo "AI Investment Analyzer - 环境设置"
echo "=========================================="

# 检查Python版本
if ! command -v python3 &> /dev/null; then
    echo "错误: 需要安装 Python 3.9+"
    exit 1
fi

PYTHON_VERSION=$(python3 -c 'import sys; print(".".join(map(str, sys.version_info[:2])))')
echo "Python版本: $PYTHON_VERSION"

# 创建虚拟环境
if [ ! -d "venv" ]; then
    echo "创建虚拟环境..."
    python3 -m venv venv
fi

# 激活虚拟环境
source venv/bin/activate

# 安装依赖
echo "安装依赖..."
pip install --upgrade pip
pip install -r requirements.txt

# 复制配置文件
echo "配置文件设置..."

if [ ! -f ".env" ]; then
    cp .env.example .env
    echo "请编辑 .env 文件，填入你的 API Keys"
fi

if [ ! -f "config/config.yaml" ]; then
    cp config/config.yaml.example config/config.yaml
fi

if [ ! -f "config/watchlist.yaml" ]; then
    cp config/watchlist.yaml.example config/watchlist.yaml
fi

# 创建数据目录
echo "创建数据目录..."
mkdir -p data/stock-agent data/convertible-bond
mkdir -p services/stock-agent/logs services/convertible-bond-api/logs

echo ""
echo "=========================================="
echo "环境设置完成!"
echo "=========================================="
echo ""
echo "下一步:"
echo "1. 编辑 .env 文件，填入你的 API Keys"
echo "2. 运行 bash scripts/start.sh 启动服务"
echo ""
