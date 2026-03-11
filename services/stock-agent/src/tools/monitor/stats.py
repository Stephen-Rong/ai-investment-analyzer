"""
缓存统计模块
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))


async def print_cache_stats():
    """打印缓存统计信息"""
    from src.tools.unified_cache import get_unified_cache
    
    cache = get_unified_cache()
    stats = await cache.get_stats()
    
    print("\n" + "="*60)
    print("📊 统一缓存统计")
    print("="*60)
    
    print(f"\n总条目数: {stats['total']}")
    print(f"有效条目: {stats['valid']}")
    print(f"过期条目: {stats['expired']}")
    
    if stats['valid'] > 0:
        hit_rate = (stats['valid'] / stats['total']) * 100
        print(f"命中率: {hit_rate:.1f}%")
    
    print("\n📁 按类别统计:")
    print("-"*60)
    
    for category, data in stats.get('by_category', {}).items():
        total = data.get('total', 0)
        valid = data.get('valid', 0)
        print(f"  {category:25s} | 总: {total:5d} | 有效: {valid:5d}")
    
    news_stats = stats.get('news_stream', {})
    print(f"\n📰 新闻流:")
    print(f"  总新闻数: {news_stats.get('total_news', 0)}")
    print(f"  有效新闻: {news_stats.get('valid', 0)}")
    print(f"  过期新闻: {news_stats.get('expired', 0)}")
    
    print("\n" + "="*60)


if __name__ == "__main__":
    asyncio.run(print_cache_stats())
