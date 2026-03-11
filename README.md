# AI Investment Analyzer

[English](./README_EN.md) | 中文

<p align="center">
  <img src="assets/Index.jpg" alt="首页" width="800">
</p>

AI驱动的A股/港股通股票分析与可转债量化策略系统

## 特性

- 🤖 **AI 股票分析**: 10-Agent 专业团队，支持基本面、技术面、情绪、行业、宏观分析
- 💎 **可转债策略**: 5种量化策略（双低轮动、多因子、配售套利、强赎博弈、正股抢权）
- ⚡ **高性能**: 严格并发控制，智能缓存
- 🆓 **免费数据**: efinance (A股/港股通) + AKShare (可转债)
- 🐳 **一键部署**: Docker Compose 支持

## 截图

### 股票分析

<p align="center">
  <img src="assets/stock_analyst.jpg" alt="股票分析" width="800">
</p>

<p align="center">
  <img src="assets/stock_analyst_report.jpg" alt="分析报告" width="800">
</p>

<p align="center">
  <img src="assets/watch_list.jpg" alt="自选股" width="800">
</p>

### 可转债策略

<p align="center">
  <img src="assets/convertible_bond.jpg" alt="可转债" width="800">
</p>

## 快速开始

### 前置要求

- Python 3.9+
- Docker & Docker Compose (可选)

### 安装

```bash
# 1. 克隆项目
git clone https://github.com/yourusername/ai-investment-analyzer.git
cd ai-investment-analyzer

# 2. 复制配置模板
cp .env.example .env
cp config/config.yaml.example config/config.yaml
cp config/watchlist.yaml.example config/watchlist.yaml

# 3. 编辑 .env，填入你的 API Key
nano .env
```

### 方式一：本地运行

```bash
# 安装依赖
pip install -r requirements.txt

# 启动服务 (需要先配置 .env)
bash scripts/start_services.sh

# 启动前端
bash scripts/start_web.sh

# 访问 http://localhost
```

### 方式二：Docker 部署

```bash
# 构建并启动
docker-compose up -d

# 访问 http://localhost
```

## 配置说明

### .env (必需)

```bash
# 至少配置一个 LLM API Key
DEEPSEEK_API_KEY=your_key_here
```

可选: `MOONSHOT_API_KEY`, `ZHIPUAI_API_KEY`, `DASHSCOPE_API_KEY`

### config.yaml (可选)

高级配置：模型选择、超参数、策略参数

### watchlist.yaml (可选)

自选股配置

详见 [配置文档](./docs/CONFIG.md)

## API

### 股票分析

```bash
# 分析股票
curl -X POST http://localhost:8081/api/stock-agents/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "分析贵州茅台"}'
```

### 可转债策略

```bash
# 双低策略
curl http://localhost:8082/api/strategies/dual_low/run
```

详见 [API 文档](./docs/API.md)

## 系统架构

<p align="center">
  <img src="docs/architecture.svg" alt="架构图" width="800">
</p>

详见 [架构文档](./docs/ARCHITECTURE.md)

## 技术栈

| 组件 | 技术 |
|------|------|
| 前端 | HTML5, CSS3, JavaScript |
| Agent | LangGraph, LangChain |
| LLM | DeepSeek, Moonshot, Zhipu |
| 数据 | efinance, AKShare |
| 框架 | FastAPI |
| 部署 | Docker |

## 贡献

欢迎提交 Issue 和 Pull Request！

## 许可证

MIT License
