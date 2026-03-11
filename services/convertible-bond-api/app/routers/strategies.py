"""
策略分析API路由
"""
from fastapi import APIRouter, Query
import traceback

router = APIRouter()


@router.get("/dual-low")
async def get_dual_low_strategy(scenario: str = "balanced", force_refresh: bool = False):
    """
    获取双低轮动策略结果
    
    - scenario: 策略场景 (conservative/balanced/aggressive)
    - force_refresh: 是否强制刷新缓存
    """
    from app.services.strategy_service import StrategyService
    
    try:
        service = StrategyService()
        return await service.get_dual_low_strategy(scenario, force_refresh)
    except Exception as e:
        return {"error": str(e), "detail": traceback.format_exc()}


@router.get("/multi-factor")
async def get_multi_factor_strategy(force_refresh: bool = False):
    """获取多因子策略结果"""
    from app.services.strategy_service import StrategyService
    
    try:
        service = StrategyService()
        return await service.get_multi_factor_strategy(force_refresh)
    except Exception as e:
        return {"error": str(e), "detail": traceback.format_exc()}


@router.get("/allotment")
async def get_allotment_strategy(force_refresh: bool = False):
    """获取配售套利策略结果"""
    from app.services.strategy_service import StrategyService
    
    try:
        service = StrategyService()
        return await service.get_allotment_strategy(force_refresh)
    except Exception as e:
        return {"error": str(e), "detail": traceback.format_exc()}


@router.get("/redemption")
async def get_redemption_strategy(force_refresh: bool = False):
    """获取强赎博弈策略结果"""
    from app.services.strategy_service import StrategyService
    
    try:
        service = StrategyService()
        return await service.get_redemption_strategy(force_refresh)
    except Exception as e:
        return {"error": str(e), "detail": traceback.format_exc()}


@router.get("/stock-hunting")
async def get_stock_hunting_strategy(force_refresh: bool = False):
    """获取抢权博弈策略结果"""
    from app.services.strategy_service import StrategyService
    
    try:
        service = StrategyService()
        return await service.get_stock_hunting_strategy(force_refresh)
    except Exception as e:
        return {"error": str(e), "detail": traceback.format_exc()}


@router.get("/progress")
async def get_bond_progress(force_refresh: bool = False):
    """获取转债发行进度"""
    from app.services.strategy_service import StrategyService
    
    try:
        service = StrategyService()
        return await service.get_bond_progress(force_refresh)
    except Exception as e:
        return {"error": str(e), "detail": traceback.format_exc()}


@router.post("/run-all")
async def run_all_strategies():
    """运行所有策略（后台任务）"""
    from app.services.strategy_service import StrategyService
    
    try:
        service = StrategyService()
        return await service.run_all_strategies()
    except Exception as e:
        return {"error": str(e), "detail": traceback.format_exc()}
