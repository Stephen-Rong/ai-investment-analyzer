"""
智能缓存管理模块
支持估值数据缓存，带TTL过期和增量更新
"""
import json
import hashlib
from pathlib import Path
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
import pandas as pd


class SmartCache:
    """智能缓存管理器"""
    
    def __init__(self, cache_dir: str = "data/cache", default_ttl_hours: int = 2):
        """
        初始化缓存管理器
        
        Args:
            cache_dir: 缓存目录
            default_ttl_hours: 默认过期时间（小时）
        """
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.default_ttl = timedelta(hours=default_ttl_hours)
        self._memory_cache: Dict[str, Any] = {}  # 内存缓存
        self._cache_stats = {
            'hits': 0,
            'misses': 0,
            'saves': 0,
            'errors': 0
        }
    
    def get(
        self, 
        key: str, 
        ttl: Optional[timedelta] = None,
        use_memory: bool = True
    ) -> Optional[Any]:
        """
        获取缓存数据
        
        Args:
            key: 缓存键
            ttl: 自定义过期时间（None使用默认）
            use_memory: 是否使用内存缓存
        
        Returns:
            缓存数据或None
        """
        # 1. 检查内存缓存
        if use_memory and key in self._memory_cache:
            data, timestamp = self._memory_cache[key]
            check_ttl = ttl or self.default_ttl
            if datetime.now() - timestamp < check_ttl:
                self._cache_stats['hits'] += 1
                return data
            else:
                # 内存缓存过期，清理
                del self._memory_cache[key]
        
        # 2. 检查磁盘缓存
        cache_file = self._get_cache_file(key)
        if not cache_file.exists():
            self._cache_stats['misses'] += 1
            return None
        
        try:
            with open(cache_file, 'r', encoding='utf-8') as f:
                cache_entry = json.load(f)
            
            # 检查过期
            cached_time = datetime.fromisoformat(cache_entry.get('timestamp', '2000-01-01'))
            check_ttl = ttl or self.default_ttl
            
            if datetime.now() - cached_time > check_ttl:
                self._cache_stats['misses'] += 1
                return None
            
            # 加载到内存缓存
            data = cache_entry.get('data')
            if use_memory:
                self._memory_cache[key] = (data, cached_time)
            
            self._cache_stats['hits'] += 1
            return data
            
        except Exception as e:
            self._cache_stats['errors'] += 1
            return None
    
    def set(
        self, 
        key: str, 
        data: Any, 
        use_memory: bool = True,
        merge_func: Optional[Any] = None
    ):
        """
        设置缓存数据（支持增量更新）
        
        Args:
            key: 缓存键
            data: 要缓存的数据
            use_memory: 是否同时缓存到内存
            merge_func: 合并函数（用于增量更新）
        """
        try:
            cache_file = self._get_cache_file(key)
            
            # 如果存在旧数据且提供了合并函数，进行合并
            if merge_func and cache_file.exists():
                try:
                    with open(cache_file, 'r', encoding='utf-8') as f:
                        old_cache = json.load(f)
                    old_data = old_cache.get('data')
                    if old_data is not None:
                        data = merge_func(old_data, data)
                except:
                    pass  # 合并失败就使用新数据
            
            # 保存到磁盘
            cache_entry = {
                'timestamp': datetime.now().isoformat(),
                'key': key,
                'data': data
            }
            
            with open(cache_file, 'w', encoding='utf-8') as f:
                json.dump(cache_entry, f, ensure_ascii=False, indent=2)
            
            # 保存到内存
            if use_memory:
                self._memory_cache[key] = (data, datetime.now())
            
            self._cache_stats['saves'] += 1
            
        except Exception as e:
            self._cache_stats['errors'] += 1
            print(f"   ⚠️ 缓存保存失败 [{key}]: {e}")
    
    def get_dataframe(
        self,
        key: str,
        filter_key: Optional[str] = None,
        filter_values: Optional[List] = None,
        ttl: Optional[timedelta] = None
    ) -> Optional[pd.DataFrame]:
        """
        获取DataFrame类型的缓存
        
        Args:
            key: 缓存键
            filter_key: 筛选字段
            filter_values: 筛选值列表
            ttl: 自定义过期时间
        
        Returns:
            DataFrame或None
        """
        data = self.get(key, ttl=ttl)
        if data is None:
            return None
        
        try:
            df = pd.DataFrame(data)
            
            # 筛选特定值
            if filter_key and filter_values and not df.empty:
                df = df[df[filter_key].isin(filter_values)]
            
            return df
        except:
            return None
    
    def set_dataframe(
        self,
        key: str,
        df: pd.DataFrame,
        merge_key: Optional[str] = None,
        use_memory: bool = True
    ):
        """
        保存DataFrame到缓存（支持增量更新）
        
        Args:
            key: 缓存键
            df: DataFrame数据
            merge_key: 合并主键（用于增量更新）
            use_memory: 是否同时缓存到内存
        """
        def merge_func(old_data, new_data):
            """合并函数：基于merge_key去重"""
            if not merge_key:
                return new_data
            
            try:
                old_df = pd.DataFrame(old_data)
                new_df = pd.DataFrame(new_data)
                
                # 合并并去重（新数据覆盖旧数据）
                combined = pd.concat([old_df, new_df], ignore_index=True)
                combined = combined.drop_duplicates(subset=[merge_key], keep='last')
                
                return combined.to_dict('records')
            except:
                return new_data
        
        data = df.to_dict('records') if not df.empty else []
        self.set(key, data, use_memory=use_memory, merge_func=merge_func if merge_key else None)
    
    def delete(self, key: str):
        """删除指定缓存"""
        # 删除内存缓存
        if key in self._memory_cache:
            del self._memory_cache[key]
        
        # 删除磁盘缓存
        cache_file = self._get_cache_file(key)
        if cache_file.exists():
            cache_file.unlink()
    
    def clear(self, pattern: Optional[str] = None):
        """
        清理缓存
        
        Args:
            pattern: 匹配模式（None清理所有）
        """
        # 清理内存缓存
        if pattern:
            keys_to_remove = [k for k in self._memory_cache.keys() if pattern in k]
            for k in keys_to_remove:
                del self._memory_cache[k]
        else:
            self._memory_cache.clear()
        
        # 清理磁盘缓存
        if pattern:
            for cache_file in self.cache_dir.glob(f"*{pattern}*.json"):
                cache_file.unlink()
        else:
            for cache_file in self.cache_dir.glob("*.json"):
                cache_file.unlink()
        
        print(f"   ✅ 缓存清理完成")
    
    def clear_expired(self, max_age_hours: Optional[int] = None):
        """
        清理过期缓存
        
        Args:
            max_age_hours: 最大年龄（小时），None使用默认TTL
        """
        max_age = timedelta(hours=max_age_hours) if max_age_hours else self.default_ttl
        deleted_count = 0
        
        for cache_file in self.cache_dir.glob("*.json"):
            try:
                with open(cache_file, 'r', encoding='utf-8') as f:
                    cache_entry = json.load(f)
                
                cached_time = datetime.fromisoformat(cache_entry.get('timestamp', '2000-01-01'))
                if datetime.now() - cached_time > max_age:
                    cache_file.unlink()
                    deleted_count += 1
            except:
                continue
        
        print(f"   ✅ 清理了 {deleted_count} 个过期缓存文件")
        return deleted_count
    
    def get_stats(self) -> Dict[str, int]:
        """获取缓存统计信息"""
        return self._cache_stats.copy()
    
    def print_stats(self):
        """打印缓存统计信息"""
        stats = self._cache_stats
        total = stats['hits'] + stats['misses']
        hit_rate = (stats['hits'] / total * 100) if total > 0 else 0
        
        print("\n📊 缓存统计信息:")
        print(f"   命中次数: {stats['hits']}")
        print(f"   未命中次数: {stats['misses']}")
        print(f"   命中率: {hit_rate:.1f}%")
        print(f"   保存次数: {stats['saves']}")
        print(f"   错误次数: {stats['errors']}")
        print(f"   内存缓存项: {len(self._memory_cache)}")
    
    def _get_cache_file(self, key: str) -> Path:
        """获取缓存文件路径"""
        # 使用MD5哈希作为文件名（避免特殊字符问题）
        key_hash = hashlib.md5(key.encode()).hexdigest()[:16]
        return self.cache_dir / f"{key_hash}.json"


# 全局缓存实例（单例模式）
_global_cache: Optional[SmartCache] = None


def get_cache(cache_dir: str = "data/cache", default_ttl_hours: int = 2) -> SmartCache:
    """获取全局缓存实例"""
    global _global_cache
    if _global_cache is None:
        _global_cache = SmartCache(cache_dir=cache_dir, default_ttl_hours=default_ttl_hours)
    return _global_cache


def clear_all_cache():
    """清理所有缓存"""
    cache = get_cache()
    cache.clear()


# ========== 使用示例 ==========

if __name__ == "__main__":
    # 示例1: 基础使用
    cache = SmartCache()
    
    # 保存数据
    cache.set("test_key", {"data": "value"})
    
    # 获取数据
    data = cache.get("test_key")
    print(f"获取数据: {data}")
    
    # 示例2: DataFrame缓存（支持增量更新）
    import pandas as pd
    
    df1 = pd.DataFrame({
        'code': ['000001', '000002'],
        'price': [10.0, 20.0]
    })
    cache.set_dataframe("stock_prices", df1, merge_key='code')
    
    # 增量更新
    df2 = pd.DataFrame({
        'code': ['000002', '000003'],
        'price': [21.0, 30.0]
    })
    cache.set_dataframe("stock_prices", df2, merge_key='code')
    
    # 获取（会自动合并）
    df_result = cache.get_dataframe("stock_prices")
    print(f"\n合并后的数据:")
    print(df_result)
    
    # 示例3: 筛选获取
    df_filtered = cache.get_dataframe("stock_prices", filter_key='code', filter_values=['000001', '000003'])
    print(f"\n筛选后的数据:")
    print(df_filtered)
    
    # 打印统计
    cache.print_stats()
