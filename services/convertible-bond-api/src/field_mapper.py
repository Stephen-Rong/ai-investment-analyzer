"""
字段映射处理模块
统一管理和处理不同数据源的字段映射
"""
from typing import Dict, List, Optional, Any
import pandas as pd


class FieldMapper:
    """字段映射器 - 统一管理不同数据源的字段映射"""
    
    # 估值数据源字段映射
    VALUATION_FIELD_MAPS = {
        "stock_zh_a_spot_em": {
            "代码": "stock_code",
            "市盈率": "pe", 
            "市净率": "pb",
            "总市值": "market_cap",
            "名称": "stock_name",
            "最新价": "price",
            "涨跌幅": "change_pct"
        },
        "stock_zh_a_spot": {
            "代码": "stock_code",
            "市盈率": "pe",
            "市净率": "pb", 
            "市值": "market_cap",
            "名称": "stock_name"
        },
        "baostock": {
            "code": "stock_code",
            "peTTM": "pe",
            "pbMRQ": "pb",
            "close": "price",
            "date": "trade_date"
        }
    }
    
    # 转债数据源字段映射
    BOND_FIELD_MAPS = {
        "bond_zh_hs_cov_spot": {
            "代码": "bond_code",
            "名称": "bond_name", 
            "最新价": "price",
            "涨跌幅": "change_pct",
            "成交额": "volume"
        },
        "bond_zh_cov_info": {
            "债券代码": "bond_code",
            "债券简称": "bond_name",
            "转股代码": "conversion_code",
            "转股价格": "conversion_price",
            "转股溢价率": "premium_rate",
            "正股代码": "stock_code",
            "正股简称": "stock_name"
        },
        "bond_cb_redeem_jsl": {
            "代码": "bond_code",
            "名称": "bond_name",
            "正股代码": "stock_code",
            "强赎触发比": "redeem_trigger_ratio",
            "强赎状态": "redeem_status"
        }
    }
    
    # 配售数据源字段映射  
    ALLOTMENT_FIELD_MAPS = {
        "jisilu": {
            "代码": "bond_code",
            "名称": "bond_name",
            "正股代码": "stock_code",
            "正股名称": "stock_name",
            "配售日期": "allotment_date",
            "每股获配": "allotment_per_share",
            "百元含权": "rights_per_100yuan",
            "预估收益": "expected_return"
        }
    }
    
    @classmethod
    def map_fields(cls, 
                   df: pd.DataFrame, 
                   source: str, 
                   data_type: str = "valuation") -> pd.DataFrame:
        """
        映射字段名
        
        Args:
            df: 原始DataFrame
            source: 数据源名称 (如 "stock_zh_a_spot_em")
            data_type: 数据类型 (valuation/bond/allotment)
        
        Returns:
            映射后的DataFrame
        """
        if df is None or df.empty:
            return df
        
        # 获取对应的数据映射
        if data_type == "valuation":
            field_map = cls.VALUATION_FIELD_MAPS.get(source, {})
        elif data_type == "bond":
            field_map = cls.BOND_FIELD_MAPS.get(source, {})
        elif data_type == "allotment":
            field_map = cls.ALLOTMENT_FIELD_MAPS.get(source, {})
        else:
            field_map = {}
        
        if not field_map:
            return df
        
        # 只映射存在的字段
        existing_cols = {k: v for k, v in field_map.items() if k in df.columns}
        
        if existing_cols:
            df = df.rename(columns=existing_cols)
        
        return df
    
    @classmethod
    def get_standard_fields(cls, data_type: str = "valuation") -> List[str]:
        """获取标准字段列表"""
        if data_type == "valuation":
            return ["stock_code", "pe", "pb", "market_cap", "price"]
        elif data_type == "bond":
            return ["bond_code", "bond_name", "price", "conversion_price", 
                    "stock_code", "premium_rate"]
        elif data_type == "allotment":
            return ["bond_code", "stock_code", "allotment_date", 
                    "rights_per_100yuan", "expected_return"]
        return []
    
    @classmethod
    def ensure_columns(cls, 
                       df: pd.DataFrame, 
                       required_cols: List[str],
                       fill_value: Any = 0) -> pd.DataFrame:
        """
        确保DataFrame包含必需的列
        
        Args:
            df: 输入DataFrame
            required_cols: 必需的列名列表
            fill_value: 缺失列的填充值
        
        Returns:
            补充缺失列后的DataFrame
        """
        for col in required_cols:
            if col not in df.columns:
                df[col] = fill_value
        return df
    
    @classmethod
    def normalize_valuation_data(cls, df: pd.DataFrame, source: str) -> pd.DataFrame:
        """
        标准化估值数据
        
        统一处理不同来源的估值数据，输出标准格式
        """
        if df is None or df.empty:
            return df
        
        # 1. 字段映射
        df = cls.map_fields(df, source, "valuation")
        
        # 2. 确保标准字段存在
        standard_fields = cls.get_standard_fields("valuation")
        df = cls.ensure_columns(df, standard_fields, fill_value=0)
        
        # 3. 数据类型转换
        numeric_cols = ["pe", "pb", "market_cap", "price"]
        for col in numeric_cols:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)
        
        # 4. 添加数据来源标记
        df["source"] = source
        
        return df


# 便捷函数

def map_valuation_fields(df: pd.DataFrame, source: str) -> pd.DataFrame:
    """映射估值数据字段"""
    return FieldMapper.map_fields(df, source, "valuation")


def map_bond_fields(df: pd.DataFrame, source: str) -> pd.DataFrame:
    """映射转债数据字段"""
    return FieldMapper.map_fields(df, source, "bond")


def standardize_columns(df: pd.DataFrame, data_type: str = "valuation") -> pd.DataFrame:
    """标准化列名"""
    standard_fields = FieldMapper.get_standard_fields(data_type)
    return FieldMapper.ensure_columns(df, standard_fields)


# ========== 使用示例 ==========

if __name__ == "__main__":
    import pandas as pd
    
    # 示例1: 映射AKShare数据
    df_ak = pd.DataFrame({
        "代码": ["000001", "600519"],
        "名称": ["平安银行", "贵州茅台"],
        "市盈率": [5.2, 25.1],
        "市净率": [0.8, 8.5],
        "总市值": [2000, 18000]
    })
    
    print("原始数据:")
    print(df_ak)
    print("\n字段:", df_ak.columns.tolist())
    
    df_mapped = FieldMapper.normalize_valuation_data(df_ak, "stock_zh_a_spot_em")
    
    print("\n映射后:")
    print(df_mapped)
    print("\n字段:", df_mapped.columns.tolist())
    
    # 示例2: 处理Baostock数据
    df_bs = pd.DataFrame({
        "code": ["sh.600519"],
        "peTTM": [25.1],
        "pbMRQ": [8.5],
        "close": [1800]
    })
    
    print("\n\nBaostock原始数据:")
    print(df_bs)
    
    df_bs_mapped = FieldMapper.normalize_valuation_data(df_bs, "baostock")
    
    print("\nBaostock映射后:")
    print(df_bs_mapped)
