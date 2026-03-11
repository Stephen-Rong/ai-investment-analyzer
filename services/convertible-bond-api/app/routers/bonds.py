"""
转债数据API路由
"""
from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from typing import Optional
from pydantic import BaseModel

router = APIRouter()


class BondListResponse(BaseModel):
    """转债列表响应"""
    total: int
    bonds: list


@router.get("/list", response_model=BondListResponse)
async def get_bond_list(force_refresh: bool = False):
    """
    获取转债列表
    
    - force_refresh: 是否强制刷新缓存
    """
    from app.services.bond_service import BondService
    
    service = BondService()
    bonds = await service.get_bond_list(force_refresh=force_refresh)
    
    return JSONResponse(
        content={"total": len(bonds), "bonds": bonds}
    )


@router.get("/spot")
async def get_bond_spot():
    """获取实时行情"""
    from app.services.bond_service import BondService
    
    service = BondService()
    data = await service.get_bond_spot()
    return JSONResponse(content=data)


@router.get("/{bond_code}")
async def get_bond_detail(bond_code: str):
    """获取单个转债详情"""
    from app.services.bond_service import BondService
    
    service = BondService()
    bond = await service.get_bond_detail(bond_code)
    
    if not bond:
        raise HTTPException(status_code=404, detail="转债不存在")
    
    return bond
