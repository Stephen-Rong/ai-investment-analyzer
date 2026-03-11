"""API 路由 - 独立版本（无CEO）"""

import asyncio
import hashlib
import json
import logging
import time
from typing import Optional, Dict, Any
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from src.teams.dev.workflow import get_agent_progress

# 并发控制 - 最大3个并发请求
MAX_CONCURRENT_REQUESTS = 3
concurrency_semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)

# 请求去重缓存 (message_hash -> timestamp)
_request_cache = {}
_request_lock = asyncio.Lock()
CACHE_TTL = 60  # 60秒内相同消息不重复处理
MAX_CACHE_SIZE = 1000  # 缓存最大条目数

logger = logging.getLogger(__name__)

router = APIRouter()


def _get_message_hash(message: str, session_id: str) -> str:
    """生成消息哈希用于去重"""
    return hashlib.md5(f"{session_id}:{message[:100]}".encode()).hexdigest()


async def _is_duplicate(message: str, session_id: str) -> bool:
    """检查是否为重复请求"""
    msg_hash = _get_message_hash(message, session_id)
    current_time = time.time()
    
    async with _request_lock:
        # 清理过期缓存（基于时间）
        expired_keys = [k for k, v in _request_cache.items() if current_time - v > CACHE_TTL]
        for k in expired_keys:
            del _request_cache[k]
        
        # 清理超过上限的条目（基于数量）
        if len(_request_cache) > MAX_CACHE_SIZE:
            sorted_items = sorted(_request_cache.items(), key=lambda x: x[1])
            for k, _ in sorted_items[:200]:
                _request_cache.pop(k, None)
        
        # 检查是否重复
        if msg_hash in _request_cache:
            return True
        
        # 添加到缓存
        _request_cache[msg_hash] = current_time
        return False


class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = None
    user_id: Optional[str] = None
    open_id: Optional[str] = None
    chat_id: Optional[str] = None
    mode: Optional[str] = "quick"  # quick, simple, detailed, deep


class ChatResponse(BaseModel):
    response: str
    session_id: str
    status: str


async def _register_user_session(session_id: str, open_id: Optional[str] = None, user_id: Optional[str] = None):
    """注册用户会话，保存 open_id"""
    if not open_id:
        return
    
    from src.memory.user_session import get_user_session_manager
    session_manager = get_user_session_manager()
    session_manager.register_user(session_id, open_id=open_id, user_id=user_id)


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest, req: Request):
    """处理聊天消息 - 直接调用 Dev Team"""
    async with concurrency_semaphore:
        try:
            session_id = request.session_id or "default"
            
            # 检查重复请求
            if await _is_duplicate(request.message, session_id):
                logger.warning(f"重复请求忽略: '{request.message[:50]}...', session_id={session_id}")
                return ChatResponse(
                    response="请求处理中，请勿重复发送",
                    session_id=session_id,
                    status="duplicate"
                )
            
            # 注册用户会话
            await _register_user_session(session_id, request.open_id, request.user_id)
            
            # 获取 Dev Team 实例
            dev_team = req.app.state.dev_team
            
            # 通过 Dev Team 处理消息
            logger.info(f"Dev Team处理请求: '{request.message}', session_id={session_id}")
            result = await dev_team.arun(
                message=request.message,
                session_id=session_id,
                user_id=request.user_id or "",
                chat_id=request.chat_id or session_id,
            )
            
            # 保存所有 agent 结果到缓存
            try:
                from src.tools.analysis_result_cache import AnalysisResultCache
                cache = AnalysisResultCache.get_instance()
                stock_symbol = result.get("stock_symbol", "")
                agent_outputs = result.get("agent_outputs", {})
                if stock_symbol and agent_outputs:
                    for agent_name, output_info in agent_outputs.items():
                        if isinstance(output_info, dict) and output_info.get("status") == "completed":
                            output_content = output_info.get("output", "")
                            if output_content:
                                await cache.set(
                                    agent=agent_name,
                                    symbol=stock_symbol,
                                    result=output_content,
                                    dependencies=[]
                                )
                    logger.info(f"[Cache] Saved {len(agent_outputs)} agent results for {stock_symbol}")
            except Exception as e:
                logger.error(f"[Cache] Failed to save results: {e}")
            
            logger.info(f"Dev Team返回结果: {result}")
            
            # 提取最终响应
            final_response = result.get("final_response", "处理完成")
            if not final_response or final_response == "处理完成":
                final_response = result.get("response", "处理完成")
            
            # 如果响应是通用的任务完成消息，尝试从agent输出中提取具体内容
            if final_response.startswith("任务完成") or final_response == "处理完成":
                agent_outputs = result.get("agent_outputs", {})
                # 优先使用 reporter 的输出（如果有的话）
                if "reporter" in agent_outputs:
                    reporter_output = agent_outputs.get("reporter", {}).get("output")
                    if reporter_output:
                        final_response = reporter_output
                # 如果没有 reporter，查找第一个完成的agent输出
                if not final_response or final_response.startswith("任务完成") or final_response == "处理完成":
                    for agent_name, output_info in agent_outputs.items():
                        if output_info.get("status") == "completed" and output_info.get("output"):
                            final_response = output_info.get("output")
                            break
            
            return ChatResponse(
                response=final_response,
                session_id=session_id,
                status="completed"
            )
            
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))


@router.get("/status")
async def get_status(req: Request):
    """获取系统状态"""
    pool = req.app.state.agent_pool
    llm_provider = req.app.state.llm_provider
    
    return {
        "agents": {
            "total": pool.count(),
            "core": pool.core_count(),
            "dynamic": pool.count() - pool.core_count()
        },
        "llm": {
            "available": llm_provider.list_models()
        }
    }


@router.get("/health")
async def health():
    """健康检查"""
    import os
    port = int(os.getenv("PORT", "8081"))
    return {
        "status": "healthy", 
        "service": "stock-agent-team",
        "type": "stock-analysis",
        "version": "1.0.0",
        "port": port,
        "description": "股票分析Agent团队服务（10个专业Agent）",
        "agents": 10,
        "concurrency_limit": 3,
        "data_source": "efinance (A股/港股通)"
    }


@router.post("/chat/stream")
@router.get("/chat/stream")
async def chat_stream():
    """
    SSE流式响应 - 已废弃，请使用 /chat/start 启动分析
    """
    return {"error": "此端点已废弃，请使用 /chat/start 启动分析"}


# 进度查询相关变量
_progress_store = {}


@router.post("/chat/start")
async def start_analysis(request: ChatRequest, req: Request):
    """
    启动分析任务，返回session_id用于轮询
    """
    import uuid
    session_id = request.session_id or f"web_{uuid.uuid4().hex[:8]}"
    mode = request.mode or "quick"
    
    # 检查是否有正在运行的相同请求（去重）
    msg_hash = _get_message_hash(request.message, session_id)
    if await _is_duplicate(request.message, session_id):
        # 检查是否有相同的任务正在运行
        for existing_session, existing_progress in _progress_store.items():
            if existing_progress.get("status") == "running":
                existing_message = existing_progress.get("message", "")
                if existing_message[:50] == request.message[:50]:
                    return {
                        "session_id": existing_session,
                        "status": "already_running",
                        "message": "相同任务已在运行中"
                    }
    
    # 初始化进度
    mode_agents = {
        "quick": 4,      # data_collector, fundamental_analyst, risk_assessor, reporter
        "simple": 6,     # + technical_analyst, sentiment_analyst
        "detailed": 7,   # + quant_strategist
        "deep": 9        # + macro_analyst, industry_researcher
    }
    total = mode_agents.get(mode, 4)
    
    _progress_store[session_id] = {
        "status": "running",
        "mode": mode,
        "message": request.message,
        "total_agents": total,
        "completed_agents": [],
        "current_agent": None,
        "stock_symbol": None,
        "start_time": time.time()
    }
    
    # 启动后台任务
    asyncio.create_task(run_analysis_async(session_id, request, req))
    
    return {
        "session_id": session_id,
        "status": "started",
        "mode": mode,
        "total_agents": total
    }


async def run_analysis_async(session_id: str, request: ChatRequest, req: Request):
    """后台运行分析任务"""
    try:
        await _register_user_session(session_id, request.open_id, request.user_id)
        dev_team = req.app.state.dev_team
        
        chat_message = request.message
        mode = request.mode or "quick"
        
        result = await dev_team.arun(
            message=chat_message,
            session_id=session_id,
            user_id=request.user_id or "",
            chat_id=session_id,
            source="web",  # 标记来源为网页，用于自动保存报告
        )
        
        stock_symbol = result.get("stock_symbol", "")
        agent_outputs = result.get("agent_outputs", {})
        
        # 保存所有 agent 结果到缓存（与 /chat 端点保持一致）
        try:
            from src.tools.analysis_result_cache import AnalysisResultCache
            cache = AnalysisResultCache.get_instance()
            if stock_symbol and agent_outputs:
                for agent_name, output_info in agent_outputs.items():
                    if isinstance(output_info, dict) and output_info.get("status") == "completed":
                        output_content = output_info.get("output", "")
                        if output_content:
                            await cache.set(
                                agent=agent_name,
                                symbol=stock_symbol,
                                result=output_content,
                                dependencies=[]
                            )
                logger.info(f"[Cache] Saved {len(agent_outputs)} agent results for {stock_symbol}")
        except Exception as e:
            logger.error(f"[Cache] Failed to save results: {e}")
        
        # 更新进度为完成
        if session_id in _progress_store:
            _progress_store[session_id]["status"] = "completed"
            _progress_store[session_id]["stock_symbol"] = stock_symbol
            _progress_store[session_id]["agent_outputs"] = {k: v for k, v in agent_outputs.items() if isinstance(v, dict)}
            _progress_store[session_id]["completed_agents"] = list(agent_outputs.keys())
            _progress_store[session_id]["end_time"] = time.time()
            
    except Exception as e:
        logger.error(f"[分析任务] 错误: {e}")
        if session_id in _progress_store:
            _progress_store[session_id]["status"] = "error"
            _progress_store[session_id]["error"] = str(e)


@router.get("/chat/status/{session_id}")
async def get_analysis_status(session_id: str):
    """
    轮询获取分析进度
    """
    if session_id not in _progress_store:
        return {
            "status": "not_found",
            "message": "未找到该分析任务"
        }
    
    progress = _progress_store[session_id]
    total = progress.get("total_agents", 4)
    
    # 从 workflow 获取实时进度
    workflow_progress = get_agent_progress(session_id)
    completed_list = workflow_progress.get("completed_agents", [])
    completed = len(completed_list)
    
    # 过滤掉 coordinator，只计算实际 agent
    actual_completed = [a for a in completed_list if a != "coordinator"]
    completed = len(actual_completed)
    
    # 计算进度百分比
    progress_percent = int(completed / total * 100) if total > 0 else 0
    
    return {
        "status": progress["status"],
        "mode": progress.get("mode", "quick"),
        "total_agents": total,
        "completed_agents": actual_completed,
        "progress": progress_percent,
        "current_agent": workflow_progress.get("current_agent"),
        "stock_symbol": progress.get("stock_symbol"),
        "agent_outputs": progress.get("agent_outputs", {}),
        "start_time": progress.get("start_time"),
        "error": progress.get("error")
    }


@router.get("/analysis/{symbol}")
async def get_analysis_result(symbol: str, req: Request):
    """
    获取股票分析结果 - 从缓存读取各Agent分析结果
    """
    try:
        from src.tools.analysis_result_cache import AnalysisResultCache
        cache = AnalysisResultCache.get_instance()
        
        agents = [
            "coordinator", "data_collector", "fundamental_analyst",
            "technical_analyst", "sentiment_analyst", "industry_researcher",
            "macro_analyst", "quant_strategist", "risk_assessor", "reporter"
        ]
        
        results = {}
        for agent_name in agents:
            result = await cache.get(agent_name, symbol)
            if result and result.result:
                results[agent_name] = {
                    "output": result.result,
                    "timestamp": result.timestamp
                }
        
        if not results:
            raise HTTPException(status_code=404, detail=f"未找到 {symbol} 的分析结果")
        
        return {
            "symbol": symbol,
            "agents": results,
            "timestamp": time.time()
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"获取分析结果失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))


WATCHLIST_PATH = os.environ.get("WATCHLIST_PATH", "./data/watchlist.yaml")


def _load_watchlist() -> Dict[str, Any]:
    """加载watchlist.yaml"""
    import yaml
    try:
        with open(WATCHLIST_PATH, 'r', encoding='utf-8') as f:
            return yaml.safe_load(f) or {}
    except FileNotFoundError:
        return {"watchlist": [], "industries": [], "industry_keywords": {}}
    except Exception as e:
        logger.error(f"加载watchlist失败: {e}")
        return {"watchlist": [], "industries": [], "industry_keywords": {}}


def _save_watchlist(data: Dict[str, Any]) -> bool:
    """保存watchlist.yaml"""
    import yaml
    try:
        with open(WATCHLIST_PATH, 'w', encoding='utf-8') as f:
            yaml.dump(data, f, allow_unicode=True, default_flow_style=False, sort_keys=False)
        return True
    except Exception as e:
        logger.error(f"保存watchlist失败: {e}")
        return False


@router.get("/watchlist")
async def get_watchlist():
    """获取自选股列表"""
    data = _load_watchlist()
    return {
        "watchlist": data.get("watchlist", []),
        "industries": data.get("industries", []),
        "industry_keywords": data.get("industry_keywords", {})
    }


class WatchlistUpdateRequest(BaseModel):
    watchlist: Optional[list] = None
    industries: Optional[list] = None


@router.post("/watchlist")
async def update_watchlist(request: WatchlistUpdateRequest):
    """更新自选股列表"""
    data = _load_watchlist()
    
    if request.watchlist is not None:
        data["watchlist"] = request.watchlist
    
    if request.industries is not None:
        data["industries"] = request.industries
    
    if _save_watchlist(data):
        return {"status": "success", "message": "自选股列表已更新"}
    else:
        raise HTTPException(status_code=500, detail="保存失败")


class StockAddRequest(BaseModel):
    symbol: str
    name: str
    market: str = "sh"


@router.post("/watchlist/stock")
async def add_stock(request: StockAddRequest):
    """添加单只股票到自选股"""
    data = _load_watchlist()
    
    watchlist = data.get("watchlist", [])
    
    for stock in watchlist:
        if stock.get("symbol") == request.symbol:
            raise HTTPException(status_code=400, detail=f"股票 {request.symbol} 已在自选股中")
    
    watchlist.append({
        "symbol": request.symbol,
        "name": request.name,
        "market": request.market
    })
    
    data["watchlist"] = watchlist
    
    if _save_watchlist(data):
        return {"status": "success", "message": f"已添加 {request.name} ({request.symbol})"}
    else:
        raise HTTPException(status_code=500, detail="保存失败")


@router.delete("/watchlist/stock/{symbol}")
async def remove_stock(symbol: str):
    """从自选股中删除股票"""
    data = _load_watchlist()
    
    watchlist = data.get("watchlist", [])
    original_count = len(watchlist)
    
    watchlist = [s for s in watchlist if s.get("symbol") != symbol]
    
    if len(watchlist) == original_count:
        raise HTTPException(status_code=404, detail=f"未找到股票 {symbol}")
    
    data["watchlist"] = watchlist
    
    if _save_watchlist(data):
        return {"status": "success", "message": f"已删除 {symbol}"}
    else:
        raise HTTPException(status_code=500, detail="保存失败")


class IndustryAddRequest(BaseModel):
    name: str


@router.post("/watchlist/industry")
async def add_industry(request: IndustryAddRequest):
    """添加关注行业"""
    data = _load_watchlist()
    
    industries = data.get("industries", [])
    
    if request.name in industries:
        raise HTTPException(status_code=400, detail=f"行业 {request.name} 已在关注列表中")
    
    industries.append(request.name)
    data["industries"] = industries
    
    if request.name not in data.get("industry_keywords", {}):
        if "industry_keywords" not in data:
            data["industry_keywords"] = {}
        data["industry_keywords"][request.name] = []
    
    if _save_watchlist(data):
        return {"status": "success", "message": f"已添加行业 {request.name}"}
    else:
        raise HTTPException(status_code=500, detail="保存失败")


@router.delete("/watchlist/industry/{name}")
async def remove_industry(name: str):
    """删除关注行业"""
    data = _load_watchlist()
    
    industries = data.get("industries", [])
    original_count = len(industries)
    
    industries = [i for i in industries if i != name]
    
    if len(industries) == original_count:
        raise HTTPException(status_code=404, detail=f"未找到行业 {name}")
    
    data["industries"] = industries
    
    if name in data.get("industry_keywords", {}):
        del data["industry_keywords"][name]
    
    if _save_watchlist(data):
        return {"status": "success", "message": f"已删除行业 {name}"}
    else:
        raise HTTPException(status_code=500, detail="保存失败")


@router.get("/watchlist/keywords")
async def get_industry_keywords():
    """获取所有行业关键字映射"""
    data = _load_watchlist()
    return data.get("industry_keywords", {})


class KeywordsUpdateRequest(BaseModel):
    keywords: list


@router.post("/watchlist/keywords/{industry}")
async def update_industry_keywords(industry: str, request: KeywordsUpdateRequest):
    """更新行业关键字映射"""
    data = _load_watchlist()
    
    if "industry_keywords" not in data:
        data["industry_keywords"] = {}
    
    data["industry_keywords"][industry] = request.keywords
    
    if _save_watchlist(data):
        return {"status": "success", "message": f"已更新 {industry} 的关键字"}
    else:
        raise HTTPException(status_code=500, detail="保存失败")


@router.delete("/watchlist/keywords/{industry}")
async def delete_industry_keywords(industry: str):
    """删除行业关键字映射"""
    data = _load_watchlist()
    
    if industry in data.get("industry_keywords", {}):
        del data["industry_keywords"][industry]
        
        if _save_watchlist(data):
            return {"status": "success", "message": f"已删除 {industry} 的关键字"}
        else:
            raise HTTPException(status_code=500, detail="保存失败")
    else:
        raise HTTPException(status_code=404, detail=f"未找到行业 {industry} 的关键字")


# ========== 新闻API ==========

# 宏观新闻来源
MACRO_SOURCES = ["财新网", "东方财富_财经", "证券时报", "第一财经"]



def deduplicate_news(news_list: list, by_title: bool = False) -> list:
    """新闻去重：按 news_id 或标题去重"""
    seen = set()
    unique_news = []
    for item in news_list:
        key = item.get("title", "") if by_title else item.get("news_id", "")
        if key and key not in seen:
            seen.add(key)
            unique_news.append(item)
    return unique_news


@router.get("/news")
async def get_news(type: str = "all", limit: int = 50, offset: int = 0):
    """获取新闻列表"""
    try:
        from src.tools.unified_cache import get_unified_cache
        cache = get_unified_cache()
        
        # 获取总数
        total = 0
        
        if type == "macro":
            # 宏观新闻：获取所有 MACRO symbol 的新闻
            all_news = await cache.get_all_news(limit=2000, offset=0)
            news = [n for n in all_news if n.get("symbol") == "MACRO"]
            news = deduplicate_news(news, by_title=True)
            total = len(news)
            news = news[offset:offset+limit]
        elif type == "watchlist":
            data = _load_watchlist()
            symbols = [s.get("symbol") for s in data.get("watchlist", []) if s.get("symbol")]
            if not symbols:
                return {"news": [], "total": 0, "type": "watchlist"}
            # 获取所有新闻，然后过滤
            all_news = await cache.get_all_news(limit=2000, offset=0)
            news = [n for n in all_news if n.get("symbol") in symbols]
            news = deduplicate_news(news, by_title=True)
            total = len(news)
            news = news[offset:offset+limit]
        elif type == "industry":
            # 行业新闻：获取所有 industry: 开头的 symbol
            all_news = await cache.get_all_news(limit=2000, offset=0)
            news = [n for n in all_news if n.get("symbol", "").startswith("industry:")]
            news = deduplicate_news(news, by_title=True)
            total = len(news)
            news = news[offset:offset+limit]
        else:
            # 所有新闻：获取足够多的数据进行去重
            all_news = await cache.get_all_news(limit=2000, offset=0)
            news = deduplicate_news(all_news, by_title=True)
            total = len(news)
            news = news[offset:offset+limit]
        
        formatted_news = [{
            "news_id": item.get("news_id"),
            "title": item.get("title", ""),
            "content": item.get("content", ""),
            "url": item.get("url", ""),
            "source": item.get("source", ""),
            "symbol": item.get("symbol", ""),
            "publish_time": item.get("publish_time")
        } for item in news]
        
        return {"news": formatted_news, "total": total, "type": type, "limit": limit, "offset": offset}
    except Exception as e:
        logger.error(f"获取新闻失败：{e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/news/sources")
async def get_news_sources():
    """获取所有新闻来源统计"""
    try:
        from src.tools.unified_cache import get_unified_cache
        cache = get_unified_cache()
        
        # 获取所有新闻
        all_news = await cache.get_all_news(limit=1000, offset=0)
        
        # 统计来源
        source_stats = {}
        for item in all_news:
            source = item.get("source", "未知")
            source_stats[source] = source_stats.get(source, 0) + 1
        
        return {
            "sources": source_stats,
            "total": len(all_news)
        }
        
    except Exception as e:
        logger.error(f"获取新闻来源统计失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ==================== 新闻API ====================

@router.get("/news")
async def get_news(
    type: str = "all",
    limit: int = 50,
    offset: int = 0
):
    """
    获取新闻列表
    
    参数:
        type: 新闻类型 (all/macro/industry/watchlist)
        limit: 返回数量限制
        offset: 分页偏移量
    """
    try:
        from src.tools.unified_cache import get_unified_cache
        
        cache = get_unified_cache()
        
        # 宏观新闻来源列表
        macro_sources = ["财新网", "宏观", "东方财富_财经"]
        
        # 获取总数
        total = 0
        
        if type == "macro":
            # 宏观新闻：从特定来源获取
            news = await cache.get_all_news(
                limit=limit,
                offset=offset,
                sources=macro_sources
            )
            total = await cache.get_news_count(sources=macro_sources)
        elif type == "watchlist":
            # 自选股新闻：从用户的watchlist获取symbol列表
            watchlist_data = _load_watchlist()
            watchlist = watchlist_data.get("watchlist", [])
            symbols = [s.get("symbol") for s in watchlist if s.get("symbol")]
            
            if not symbols:
                return {"news": [], "total": 0, "type": type}
            
            news = await cache.get_news_by_symbols(
                symbols=symbols,
                limit=limit,
                offset=offset
            )
            total = await cache.get_news_count(symbols=symbols)
        elif type == "industry":
            # 行业新闻：获取所有新闻但过滤掉纯个股新闻
            all_news = await cache.get_all_news(limit=limit * 2, offset=offset)
            # 过滤：排除纯个股新闻（symbol是6位数字代码的）
            news = [n for n in all_news if not (n.get("symbol", "").isdigit() and len(n.get("symbol", "")) == 6)]
            news = news[:limit]
            total = await cache.get_news_count()
        else:
            # 所有新闻
            all_news = await cache.get_all_news(limit=limit * 3, offset=0)
            news = deduplicate_news(all_news, by_title=True)
            total = len(news)
            news = news[offset:offset+limit]
        
        # 格式化返回数据
        formatted_news = []
        for item in news:
            formatted_news.append({
                "news_id": item.get("news_id"),
                "title": item.get("title", ""),
                "content": item.get("content", ""),
                "url": item.get("url", ""),
                "source": item.get("source", ""),
                "symbol": item.get("symbol", ""),
                "publish_time": item.get("publish_time")
            })
        
        return {
            "news": formatted_news,
            "total": total,
            "type": type,
            "limit": limit,
            "offset": offset
        }
        
    except Exception as e:
        logger.error(f"获取新闻失败: {e}")
        raise HTTPException(status_code=500, detail=f"获取新闻失败: {str(e)}")


@router.post("/news/refresh")
async def refresh_news():
    """强制刷新新闻缓存"""
    try:
        from src.tools.unified_cache import get_unified_cache
        from src.tools.stock_data import news_crawler
        from src.tools.batch_updater import load_watchlist
        from src.tools.industry_news import IndustryNewsFetcher
        
        cache = get_unified_cache()
        
        # 清空旧新闻
        removed = await cache.clear_old_news_aggressive(days=0)
        logger.info(f"Cleared {removed} old news items")
        
        # 获取自选股列表
        config = load_watchlist()
        symbols = [item.get("symbol") for item in config.get("watchlist", []) if item.get("symbol")]
        
        # 重新抓取自选股新闻
        total_updated = 0
        for symbol in symbols:
            try:
                result = await news_crawler.ainvoke({"symbol": symbol, "limit": 50, "hours": 336})
                if result:
                    import json
                    data = json.loads(result)
                    news_list = data.get("news", [])
                    if news_list:
                        # 按新闻的实际 symbol 分别存储（排除 MACRO）
                        symbol_groups = {}
                        for item in news_list:
                            news_symbol = item.get("symbol", "")
                            # 只存储有具体股票代码的新闻，MACRO 由 news_crawler 内部处理
                            if news_symbol and news_symbol != "MACRO":
                                if news_symbol not in symbol_groups:
                                    symbol_groups[news_symbol] = []
                                symbol_groups[news_symbol].append(item)
                            
                        for news_symbol, group_news in symbol_groups.items():
                            await cache.add_news_batch(news_symbol, group_news)
                            total_updated += len(group_news)
            except Exception as e:
                logger.warning(f"Failed to refresh news for {symbol}: {e}")
        
        # 抓取行业新闻
        industries = config.get("industries", [])
        keywords_map = config.get("industry_keywords", {})
        fetcher = IndustryNewsFetcher()
        
        for industry in industries:
            try:
                keywords = keywords_map.get(industry, [industry])
                news_items = fetcher.fetch_industry_news(industry, keywords, limit=30)
                if news_items:
                    await cache.add_news_batch(f"industry:{industry}", news_items)
                    total_updated += len(news_items)
                    logger.info(f"Refreshed industry news for {industry}: {len(news_items)} items")
            except Exception as e:
                logger.warning(f"Failed to refresh industry news for {industry}: {e}")
        
        return {
            "success": True,
            "message": f"已清空并重新抓取新闻，更新了 {total_updated} 条"
        }
        
    except Exception as e:
        logger.error(f"刷新新闻失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))


class BacktestRequest(BaseModel):
    symbol_list: list
    strategy_type: str = "multi_factor"
    factor_weights: Optional[dict] = None
    config: Optional[dict] = None
    benchmark: Optional[str] = "000300"
    enable_validation: Optional[bool] = False


class BacktestResponse(BaseModel):
    success: bool
    message: str
    data: Optional[dict] = None


async def _fetch_kline_data(symbol: str, limit: int = 756):
    """从缓存获取K线数据，失败则从API获取"""
    try:
        from src.tools.unified_cache import get_unified_cache
        from src.tools.tencent_data import TencentDataFetcher
        
        # 先尝试从缓存读取
        try:
            from src.tools.unified_cache import get_unified_cache, DataCategory
            
            symbol_norm = symbol.replace('.SH', '').replace('.SZ', '').replace('.HK', '')
            
            if limit > 90:
                cache_key = f"kline:{symbol_norm}:daily:756"
            elif limit > 1:
                cache_key = f"kline:{symbol_norm}:daily:90"
            else:
                cache_key = f"kline:{symbol_norm}:daily"
            
            cache = get_unified_cache()
            cached = await cache.get(cache_key)
            
            if cached is not None:
                # 缓存中有数据
                data = cached
                
                # 安全检查
                if data is None:
                    pass  # 继续尝试API
                elif isinstance(data, list) and len(data) > 0:
                    logger.info(f"从缓存获取 {symbol} 的 {len(data)} 条K线数据")
                    return data
                elif isinstance(data, dict):
                    # 尝试从dict中提取klines
                    if data.get('data') and isinstance(data.get('data'), dict):
                        klines = data.get('data', {}).get('klines', [])
                        if klines:
                            logger.info(f"从缓存获取 {symbol} 的 {len(klines)} 条K线数据")
                            return klines
        except Exception as e:
            logger.warning(f"缓存读取失败，尝试API: {e}")
        
        # 缓存没有，从API获取
        logger.info(f"从API获取 {symbol} 的K线数据")
        klines = TencentDataFetcher.get_daily_kline(symbol, num=limit)
        
        if klines and len(klines) > 0:
            logger.info(f"从API成功获取 {symbol} 的 {len(klines)} 条K线数据")
            return klines
        
        logger.warning(f"无法获取 {symbol} 的K线数据")
        return None
    except Exception as e:
        import traceback
        logger.warning(f"获取K线数据失败 {symbol}: {e}")
        logger.warning(f"Traceback: {traceback.format_exc()}")
        return None


async def _run_backtest_with_progress(request: BacktestRequest):
    """运行回测并返回进度"""
    from src.tools.backtest_engine import BacktestEngine
    from src.tools.factors.registry import get_registry
    from src.tools.factor_calculator import calculate_all_factors
    from src.tools.performance_metrics import calculate_performance
    
    strategy_type = request.strategy_type
    factor_weights = request.factor_weights
    config = request.config or {}
    benchmark = request.benchmark or "000300"
    enable_validation = request.enable_validation or False
    
    logger.info(f"收到请求 - strategy_type: {strategy_type}, factor_weights: {factor_weights}")
    
    reg = get_registry()
    
    if factor_weights is None:
        factor_weights = reg.get_strategy_weights(strategy_type)
        logger.info(f"使用默认权重: {factor_weights}")
    
    symbols = request.symbol_list
    if not symbols:
        yield {"event": "error", "data": "error", "message": "股票列表不能为空"}
        return
    
    yield {"event": "progress", "data": "starting", "progress": 5, "message": "开始回测..."}
    
    # ===== 阶段1: 获取数据 =====
    yield {"event": "progress", "data": "fetching_data", "progress": 10, "message": "获取股票数据..."}
    
    kline_data_dict = {}
    fetch_errors = []
    
    for i, symbol in enumerate(symbols):
        klines = await _fetch_kline_data(symbol, 756)
        if klines and len(klines) >= 60:
            kline_data_dict[symbol] = {'klines': klines}  # 包装成字典
        else:
            fetch_errors.append(symbol)
    
    if len(kline_data_dict) == 0:
        yield {"event": "error", "data": "error", "message": f"无法获取任何股票的K线数据，请检查股票代码是否正确"}
        return
    
    if fetch_errors:
        logger.warning(f"部分股票数据获取失败: {fetch_errors}")
    
    yield {"event": "progress", "data": "fetching_data", "progress": 25, "message": f"成功获取 {len(kline_data_dict)}/{len(symbols)} 只股票数据"}
    
    # ===== 阶段2: 计算因子 =====
    yield {"event": "progress", "data": "calculating_factors", "progress": 30, "message": "计算因子..."}
    
    for symbol in kline_data_dict:
        data = kline_data_dict[symbol]
        klines = data.get('klines', [])
        logger.info(f"计算因子: {symbol}, K线数量: {len(klines)}, 首条数据: {klines[0] if klines else 'None'}")
        if len(klines) >= 30:
            try:
                factors_result = calculate_all_factors(symbol, klines, None, None)
                # 存储完整因子结构（包含分类）
                kline_data_dict[symbol]['factors'] = {
                    'value': factors_result.get('value', {}),
                    'momentum': factors_result.get('momentum', {}),
                    'quality': factors_result.get('quality', {}),
                    'growth': factors_result.get('growth', {}),
                    'sentiment': factors_result.get('sentiment', {}),
                }
                # 记录各因子类别的因子数量
                for cat in ['value', 'momentum', 'quality', 'growth', 'sentiment']:
                    cat_factors = factors_result.get(cat, {})
                    logger.info(f"  {symbol} {cat}因子数量: {len(cat_factors)}")
            except Exception as e:
                logger.error(f"因子计算失败: {symbol}, error: {e}")
                import traceback
                logger.error(f"Traceback: {traceback.format_exc()}")
    
    yield {"event": "progress", "data": "calculating_factors", "progress": 45, "message": "因子计算完成"}
    
    # ===== 阶段3: 运行回测 =====
    yield {"event": "progress", "data": "running_backtest", "progress": 50, "message": "运行回测..."}
    
    dates = [f"2024-{(i//20)+1:02d}-{(i%20)+1:02d}" for i in range(756)]
    
    stock_data = {}
    for symbol, data in kline_data_dict.items():
        klines = data.get('klines', [])
        prices = [float(k.get('close', 0)) for k in klines if k.get('close')]
        if prices:
            stock_data[symbol] = {
                'prices': prices,
                'factors': data.get('factors', {})
            }
    
    logger.info(f"开始回测 - 股票数: {len(stock_data)}, 因子权重: {factor_weights}")
    if stock_data:
        for symbol in stock_data:
            factors = stock_data[symbol].get('factors', {})
            logger.info(f"股票 {symbol} 因子:")
            logger.info(f"  value: {factors.get('value', {})}")
            logger.info(f"  momentum: {factors.get('momentum', {})}")
            logger.info(f"  quality: {factors.get('quality', {})}")
            logger.info(f"  growth: {factors.get('growth', {})}")
    
    if not stock_data:
        yield {"event": "error", "data": "error", "message": "股票数据不足，无法运行回测"}
        return
    
    backtest_config = {
        'top_n': config.get('top_n', 10),
        'position_ratio': config.get('position_ratio', 0.3),
        'rebalance_period': config.get('rebalance_period', 20),
        'cost_rate': config.get('cost_rate', 0.001),
        'initial_cash': config.get('initial_cash', 1000000),
        'train_ratio': config.get('train_ratio', 0.7) if enable_validation else 1.0
    }
    
    engine = BacktestEngine(backtest_config)
    result = engine.run(dates, stock_data, factor_weights)
    
    yield {"event": "progress", "data": "running_backtest", "progress": 65, "message": "回测执行完成"}
    
    # ===== 阶段4: 计算绩效 =====
    yield {"event": "progress", "data": "calculating_performance", "progress": 70, "message": "计算绩效指标..."}
    
    try:
        import numpy as np
        daily_returns = result.get('daily_returns', [])
        trades = result.get('trades', [])
        
        if daily_returns:
            total_return = np.prod([1 + r for r in daily_returns]) - 1
            annual_return = (1 + total_return) ** (252 / len(daily_returns)) - 1 if len(daily_returns) > 0 else 0
            mean_return = np.mean(daily_returns)
            std_return = np.std(daily_returns)
            sharpe = (mean_return * 252 - 0.03) / (std_return * (252 ** 0.5)) if std_return > 0 else 0
            
            # 计算最大回撤
            cumulative = np.cumprod([1 + r for r in daily_returns])
            running_max = np.maximum.accumulate(cumulative)
            drawdowns = (cumulative - running_max) / running_max
            max_drawdown = abs(np.min(drawdowns)) if len(drawdowns) > 0 else 0
            
            # 计算交易统计
            wins = 0
            losses = 0
            total_profit = 0
            total_loss = 0
            
            # 计算每日收益的胜率（看涨的日子/总交易日）
            for r in daily_returns:
                if r > 0:
                    wins += 1
                    total_profit += r
                elif r < 0:
                    losses += 1
                    total_loss += abs(r)
            
            total_days = wins + losses
            win_rate = wins / total_days if total_days > 0 else 0
            profit_loss_ratio = (total_profit / wins) / (total_loss / losses) if wins > 0 and losses > 0 else 0
            
            perf_data = {
                "returns": {
                    "total_return": round(total_return, 4),
                    "annualized_return": round(annual_return, 4)
                },
                "risk": {
                    "max_drawdown": round(max_drawdown, 4),
                    "volatility": round(std_return * (252 ** 0.5), 4)
                },
                "risk_adjusted": {
                    "sharpe_ratio": round(sharpe, 2),
                    "sortino_ratio": 0,
                    "calmar_ratio": round(annual_return / max_drawdown, 2) if max_drawdown > 0 else 0
                },
                "trading": {
                    "win_rate": round(win_rate, 4),
                    "profit_loss_ratio": round(profit_loss_ratio, 2),
                    "total_trades": len(trades)
                }
            }
        else:
            perf_data = {}
    except Exception as e:
        logger.warning(f"绩效计算失败: {e}")
        perf_data = {}
    
    yield {"event": "progress", "data": "calculating_performance", "progress": 80, "message": "绩效计算完成"}
    
    # ===== 阶段5: LLM分析 =====
    yield {"event": "progress", "data": "analyzing", "progress": 85, "message": "LLM分析中..."}
    
    try:
        from src.tools.backtest_analyzer import analyze_backtest_result, format_local_analysis
        analysis = analyze_backtest_result(perf_data)
        analysis_text = format_local_analysis(analysis)
    except Exception as e:
        logger.warning(f"分析失败: {e}")
        analysis_text = "分析生成失败"
    
    yield {"event": "progress", "data": "analyzing", "progress": 95, "message": "分析完成"}
    
    # ===== 返回结果 =====
    final_result = {
        "success": True,
        "symbol_list": symbols,
        "strategy_type": strategy_type,
        "factor_weights": factor_weights,
        "data_fetched": len(kline_data_dict),
        "data_errors": fetch_errors,
        "backtest": {
            "initial_cash": backtest_config['initial_cash'],
            "final_value": result.get('final_value', 0),
            "total_return": result.get('total_return', 0),
            "total_trades": len(result.get('trades', []))
        },
        "performance": perf_data,
        "analysis": analysis_text,
        "positions": result.get('positions', {}),
        "trades": result.get('trades', [])[-20:]  # 最近20笔交易
    }
    
    yield {"event": "complete", "data": "done", "progress": 100, "message": "回测完成", "result": final_result}


@router.post("/backtest/run")
async def run_backtest(request: Request):
    """
    运行回测 (带 SSE 进度条)
    
    POST /api/backtest/run
    {
        "symbol_list": ["600519", "000858"],
        "strategy_type": "multi_factor",
        "factor_weights": {"value": 0.2, "momentum": 0.2, ...},
        "config": {"top_n": 10, "position_ratio": 0.3}
    }
    """
    # 解析请求体
    body = await request.json()
    
    backtest_request = BacktestRequest(
        symbol_list=body.get("symbol_list", []),
        strategy_type=body.get("strategy_type", "multi_factor"),
        factor_weights=body.get("factor_weights"),
        config=body.get("config"),
        benchmark=body.get("benchmark", "000300"),
        enable_validation=body.get("enable_validation", False)
    )
    
    async def event_generator():
        try:
            async for event in _run_backtest_with_progress(backtest_request):
                yield f"data: {json.dumps(event)}\n\n"
        except Exception as e:
            logger.error(f"回测出错: {e}")
            yield f"data: {json.dumps({'event': 'error', 'data': 'error', 'message': str(e)})}\n\n"
    
    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.get("/backtest/strategies")
async def get_strategies():
    """获取可用的策略列表"""
    from src.tools.factors.registry import get_registry
    
    reg = get_registry()
    strategies = reg.get_strategy_info()
    
    return {
        "success": True,
        "data": strategies
    }


@router.get("/backtest/factors")
async def get_factors():
    """获取因子配置"""
    from src.tools.factors.registry import get_registry
    
    reg = get_registry()
    categories = reg.get_categories()
    
    return {
        "success": True,
        "data": categories
    }
