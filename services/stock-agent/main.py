#!/usr/bin/env python3
"""
Stock Agent Team Service - 主启动文件
股票分析Agent团队服务，端口8081
集成10个专业Agent，支持A股/港股通分析
"""

import os
import asyncio
import logging
from dotenv import load_dotenv
import uvicorn
from src.api.server import create_app
from src.tools.scheduler import start_scheduler

# 加载环境变量
load_dotenv()

# 配置日志
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# 创建FastAPI应用
app = create_app()

# 存储后台任务
scheduler_task = None

@app.on_event("startup")
async def startup_event():
    """服务启动时触发"""
    global scheduler_task
    logger.info("🚀 Starting up...")
    
    # 启动新闻定时调度器
    scheduler_task = asyncio.create_task(start_scheduler())
    logger.info("📰 News scheduler started")

@app.on_event("shutdown")
async def shutdown_event():
    """服务关闭时触发"""
    global scheduler_task
    logger.info("🛑 Shutting down...")
    
    if scheduler_task:
        scheduler_task.cancel()
        try:
            await scheduler_task
        except asyncio.CancelledError:
            pass

@app.get("/")
async def root():
    """根路径"""
    return {
        "service": "Stock Agent Team Service",
        "type": "stock-analysis",
        "version": "1.0.0",
        "status": "running",
        "port": os.getenv("PORT", "8081"),
        "description": "股票分析Agent团队服务（10个专业Agent）",
        "architecture": "langgraph-workflow",
        "agents": 10,
        "data_source": "efinance (A股/港股通)",
        "concurrency_limit": 3
    }

if __name__ == "__main__":
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8081"))
    
    logger.info(f"🚀 Stock Agent Team Service 启动在 http://{host}:{port}")
    logger.info(f"📊 健康检查: http://{host}:{port}/health")
    logger.info(f"📈 API端点: http://{host}:{port}/api/stock-agents/chat")
    logger.info(f"🔍 配置: 10个Agent, 并发限制3, efinance数据源")
    
    uvicorn.run(
        app,
        host=host,
        port=port,
        log_level="info"
    )
