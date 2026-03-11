# 系统架构

## 整体架构图

```
┌─────────────────────────────────────────────────────────────────────────┐
│                           AI Investment Analyzer                         │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
        ┌───────────────────────────┼───────────────────────────┐
        │                           │                           │
        ▼                           ▼                           ▼
┌───────────────┐          ┌───────────────┐          ┌───────────────┐
│   Web Frontend │          │ Stock Agent    │          │  Bond API     │
│    (Port 80)   │          │  (Port 8081)  │          │  (Port 8082)  │
└───────────────┘          └───────────────┘          └───────────────┘
        │                           │                           │
        │                    ┌──────┴──────┐                    │
        │                    │ 10-Agent    │                    │
        │                    │   Team      │                    │
        │                    └──────┬──────┘                    │
        │                           │                           │
        └───────────────────────────┼───────────────────────────┘
                                    │
                    ┌───────────────┼───────────────┐
                    │               │               │
                    ▼               ▼               ▼
            ┌───────────┐   ┌───────────┐   ┌───────────┐
            │  efinance │   │  AKShare  │   │   LLM     │
            │  (股票)   │   │  (可转债)  │   │ (自行配置)│
            └───────────┘   └───────────┘   └───────────┘
```

## 系统组件

### 1. Web 前端 (Port 80)
纯 HTML/CSS/JavaScript，无需构建
- 首页导航
- 股票分析界面（SSE实时进度）
- 报告查看（Tab切换）
- 自选股管理
- 可转债策略分析

### 2. 股票 Agent 服务 (Port 8081)
基于 LangGraph 的多Agent系统

**Agent 团队 (10个)**
| Agent | 职责 |
|-------|------|
| Coordinator | 任务分发与协调 |
| Data Collector | 数据采集 |
| Fundamental Analyst | 基本面分析 |
| Technical Analyst | 技术面分析 |
| Sentiment Analyst | 情绪分析 |
| Industry Researcher | 行业研究 |
| Macro Analyst | 宏观分析 |
| Quant Strategist | 量化策略 |
| Risk Assessor | 风险评估 |
| Reporter | 报告生成 |

**数据源**
- efinance: A股/港股通实时行情

**LLM**
- DeepSeek Chat (默认)
- 支持 Moonshot, Zhipu, Qwen, MiniMax

### 3. 可转债 API 服务 (Port 8082)
基于 FastAPI 的量化策略系统

**5种策略**
| 策略 | 说明 |
|------|------|
| 双低轮动 | 低价+低转股溢价率 |
| 多因子量化 | 四因子评分系统 |
| 配售套利 | 百元含权计算 |
| 强赎博弈 | 五维评分系统 |
| 正股抢权 | 四层优先级池 |

**数据源**
- AKShare: 免费可转债数据

## 数据流

### 股票分析流程
```
用户输入 → Web前端 → Stock Agent API → Coordinator
                                           │
                    ┌──────────────────────┼──────────────────────┐
                    │                      │                      │
                    ▼                      ▼                      ▼
              Data Collector      7个分析Agent        Reporter
                    │                      │                      │
                    └──────────────────────┼──────────────────────┘
                                           │
                                           ▼
                                    分析报告
```

### 可转债策略流程
```
用户选择策略 → Bond API → 数据获取 → 策略计算 → 结果返回
```

## 技术栈

| 层级 | 技术 |
|------|------|
| 前端 | HTML5, CSS3, JavaScript (原生) |
| API | FastAPI, uvicorn |
| Agent | LangGraph, LangChain |
| LLM | DeepSeek, Moonshot, Zhipu, Qwen |
| 数据 | efinance, AKShare |
| 部署 | Docker, Docker Compose |

## 目录结构

```
ai-investment-analyzer/
├── config/                 # 配置文件
├── docs/                   # 文档
├── services/
│   ├── stock-agent/       # 股票Agent服务
│   │   ├── src/          # 源代码
│   │   ├── config/       # Agent配置
│   │   └── requirements.txt
│   └── convertible-bond-api/ # 可转债服务
│       ├── src/          # 策略代码
│       ├── app/          # FastAPI
│       └── requirements.txt
├── web/                   # 前端
├── scripts/               # 脚本
├── assets/               # 截图资源
└── docker-compose.yml    # 部署配置
```
