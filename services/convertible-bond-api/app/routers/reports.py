"""
报告API路由
"""
from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from typing import Optional

router = APIRouter()


@router.get("/daily")
async def get_daily_report(date: Optional[str] = None):
    """
    获取综合日报
    
    - date: 日期 (YYYYMMDD)，默认为今天
    """
    from app.services.report_service import ReportService
    
    service = ReportService()
    return await service.get_daily_report(date)


@router.get("/dual-low")
async def get_dual_low_report(date: Optional[str] = None):
    """获取双低轮动报告"""
    from app.services.report_service import ReportService
    
    service = ReportService()
    return await service.get_dual_low_report(date)


@router.get("/multi-factor")
async def get_multi_factor_report(date: Optional[str] = None):
    """获取多因子策略报告"""
    from app.services.report_service import ReportService
    
    service = ReportService()
    return await service.get_multi_factor_report(date)


@router.post("/generate")
async def generate_report(report_type: str = "daily"):
    """
    生成报告
    
    - report_type: 报告类型 (daily/dual_low/multi_factor/allotment/redemption/stock_hunting)
    """
    from app.services.report_service import ReportService
    
    service = ReportService()
    result = await service.generate_report(report_type)
    
    if not result:
        raise HTTPException(status_code=500, detail="报告生成失败")
    
    return JSONResponse(content=result)
