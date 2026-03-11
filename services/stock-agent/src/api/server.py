"""FastAPI 服务 - Dev Agent Team 独立版本（无CEO）"""

from contextlib import asynccontextmanager
from dotenv import load_dotenv
from pathlib import Path
import asyncio
import logging
import os

# 加载环境变量
load_dotenv(Path(__file__).parent.parent.parent / ".env")

logger = logging.getLogger(__name__)

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from .routes import router
from ..agents.base import AgentPool, AgentFactory
from ..llm.provider import LLMProvider
from ..tools.registry import ToolRegistry
from ..teams.base import TeamRegistry
from ..teams.dev import DevTeam
from ..tools.batch_updater import get_batch_updater, setup_default_jobs


def create_team(team_name: str, agent_pool, llm_provider):
    """创建 Team"""
    team_config = TeamRegistry.get_config(team_name) or {}
    notification_config = team_config.get("notification", {})
    
    from ..teams.dev import DevTeam
    return DevTeam(
        team_name=team_name,
        team_config=team_config,
        agent_pool=agent_pool,
        llm_provider=llm_provider,
        notification_config=notification_config
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理 - 只初始化 Dev Team"""
    app.state.llm_provider = LLMProvider()
    app.state.tool_registry = ToolRegistry()
    app.state.agent_factory = AgentFactory(
        app.state.llm_provider,
        app.state.tool_registry
    )
    
    # 初始化统一缓存（确保在主事件循环中初始化，避免跨循环问题）
    from src.tools.unified_cache import get_unified_cache
    cache = get_unified_cache()
    await cache.init()
    logger.info("✅ 统一缓存已初始化")
    
    # 保留全局 AgentPool 兼容性
    app.state.agent_pool = AgentPool(
        app.state.llm_provider,
        app.state.tool_registry
    )
    await app.state.agent_pool.initialize_core_agents()
    
    # 先加载 Teams 配置
    TeamRegistry.load_teams_config("config/teams.yaml")
    
    # 加载分析模式 TTL 配置
    from src.tools.context import load_ttl_config
    stock_team_config = TeamRegistry.get_config("stock-agent-team") or {}
    ttl_config = stock_team_config.get("analysis_mode_ttl", {})
    load_ttl_config(ttl_config)
    logger.info(f"✅ TTL 配置已加载: {ttl_config}")
    
    # 创建 Stock Agent Team 的独立 AgentPool
    stock_team_config = TeamRegistry.get_config("stock-agent-team") or {}
    stock_agent_names = stock_team_config.get("agents", ["coordinator"])
    stock_agent_pool = AgentPool(app.state.llm_provider, app.state.tool_registry)
    await stock_agent_pool.initialize_from_team_config(stock_agent_names)
    
    stock_team = create_team("stock-agent-team", stock_agent_pool, app.state.llm_provider)
    TeamRegistry.register("stock-agent-team", stock_team, stock_team_config)
    
    # 将 stock_team 保存在 app.state 中供路由使用 (保持 dev_team 属性名兼容路由)
    app.state.dev_team = stock_team
    
    # 初始化并启动批量更新调度器（包含缓存清理任务）
    logger.info("🚀 初始化批量更新调度器...")
    batch_updater = get_batch_updater()
    setup_default_jobs(batch_updater)
    app.state.batch_updater = batch_updater
    app.state.batch_updater_task = asyncio.create_task(batch_updater.start(check_interval=3600))
    logger.info("✅ 批量更新调度器已启动 (包含每日04:00缓存清理, 检查间隔1小时)")
    
    # 启动定时任务调度器 (kline/financial/macro/news)
    try:
        from src.tools.scheduler import start_scheduler
        scheduler_task = asyncio.create_task(start_scheduler())
        app.state.scheduler_task = scheduler_task
        print("📰 Scheduler task created", flush=True)
        logger.info("📰 定时任务调度器已启动 (kline/financial/macro/news)")
    except Exception as e:
        print(f"ERROR starting scheduler: {e}", flush=True)
        logger.error(f"ERROR starting scheduler: {e}")
    
    yield
    
    # 关闭时停止调度器
    logger.info("🛑 停止调度器...")
    if hasattr(app.state, 'batch_updater'):
        app.state.batch_updater.stop()
    if hasattr(app.state, 'batch_updater_task'):
        app.state.batch_updater_task.cancel()
        try:
            await app.state.batch_updater_task
        except asyncio.CancelledError:
            pass
    if hasattr(app.state, 'scheduler_task'):
        app.state.scheduler_task.cancel()
        try:
            await app.state.scheduler_task
        except asyncio.CancelledError:
            pass
    logger.info("✅ 调度器已停止")


def create_app() -> FastAPI:
    """创建 FastAPI 应用"""
    app = FastAPI(
        title="Stock Agent Team Service",
        description="股票分析 Agent Team 服务（10个专业Agent，支持A股/港股通/可转债）",
        version="1.0.0",
        lifespan=lifespan
    )
    
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],  # 生产环境应限制为特定域名，如 ["https://your-domain.com"]
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    
    # 先注册 API 路由（确保优先级高于静态文件）
    app.include_router(router, prefix="/api/stock-agents")
    
    # 先注册 /health 路由（在静态文件之前）
    @app.get("/health")
    async def health():
        import os
        port = int(os.getenv("PORT", "8081"))
        return {
            "status": "healthy", 
            "service": "Stock Agent Team Service",
            "type": "stock-analysis",
            "version": "1.0.0",
            "port": port,
            "description": "股票分析Agent团队服务（10个专业Agent）",
            "endpoint": "/health",
            "api_health": "/api/stock-agents/health",
            "agents": 10,
            "concurrency_limit": 3,
            "data_source": "efinance (A股/港股通)"
        }
    
    # 添加静态文件服务 - web目录
    # web目录在 services/stock-agent/../../../../web = unified-investment-assistant/web
    web_dir = Path(__file__).parent.parent.parent.parent.parent / "web"
    if web_dir.exists():
        # 挂载 stocks 目录
        stocks_dir = web_dir / "stocks"
        if stocks_dir.exists():
            app.mount("/stocks", StaticFiles(directory=str(stocks_dir), html=True), name="stocks")
        # 挂载 bonds 目录
        bonds_dir = web_dir / "bonds"
        if bonds_dir.exists():
            app.mount("/bonds", StaticFiles(directory=str(bonds_dir), html=True), name="bonds")
        # 挂载根目录（用于访问 index.html 等）
        app.mount("/", StaticFiles(directory=str(web_dir), html=True), name="web")
        logger.info(f"✅ 静态文件服务已启动: {web_dir}")
    
    return app

app = create_app()
