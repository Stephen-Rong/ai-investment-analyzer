"""
缓存清理模块
"""

import asyncio
import sys
import argparse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from src.tools.unified_cache import DataCategory


async def run_cleanup():
    """运行缓存清理"""
    parser = argparse.ArgumentParser(description="清理缓存")
    parser.add_argument("--category", "-c", help="指定清理的类别 (all/expired/lru/news/reference)")
    parser.add_argument("--dry-run", "-n", action="store_true", help="仅预览不执行")
    parser.add_argument("--max-entries", "-m", type=int, default=1000, help="LRU保留的最大条目数")
    
    args = parser.parse_args(sys.argv[1:])
    
    print("\n" + "="*60)
    print("🧹 缓存清理")
    print("="*60)
    
    try:
        from src.tools.unified_cache import get_unified_cache, DataCategory
        
        cache = get_unified_cache()
        
        if args.category == "expired" or args.category is None or args.category == "all":
            deleted_expired = await cleanup_expired(cache, args.dry_run)
        
        if args.category == "lru" or args.category == "all":
            deleted_lru = await cleanup_lru(cache, args.max_entries, args.dry_run)
        
        if args.category == "news" or args.category == "all":
            deleted_news = await cleanup_news(cache, args.dry_run)
        
        if args.category == "reference" or args.category == "all":
            deleted_ref = await cleanup_reference(cache, args.dry_run)
        
        if args.category == "all":
            await cleanup_all(cache, args.dry_run)
        
        print("\n清理完成!")
        
    except Exception as e:
        print(f"\n清理失败: {str(e)}")
    
    print("="*60)


async def cleanup_expired(cache, dry_run: bool = False) -> int:
    """清理过期缓存"""
    print("\n📦 清理过期缓存...")
    
    if dry_run:
        stats = await cache.get_stats()
        expired = stats.get("expired", 0)
        print(f"  将会清理 {expired} 条过期缓存")
        return expired
    
    deleted = await cache.clear_expired()
    print(f"  已清理 {deleted} 条过期缓存")
    return deleted


async def cleanup_lru(cache, max_entries: int = 1000, dry_run: bool = False) -> int:
    """清理LRU参考数据"""
    print("\n📚 清理LRU参考数据...")
    
    if dry_run:
        stats = await cache.get_stats()
        category_stats = stats.get("by_category", {})
        ref_count = category_stats.get(DataCategory.REFERENCE_DATA.value, {}).get("total", 0)
        to_delete = max(0, ref_count - max_entries)
        print(f"  将会清理 {to_delete} 条参考数据 (保留 {max_entries} 条)")
        return to_delete
    
    deleted = await cache.cleanup_lru(max_entries)
    print(f"  已清理 {deleted} 条参考数据")
    return deleted


async def cleanup_news(cache, dry_run: bool = False) -> int:
    """清理过期新闻"""
    print("\n📰 清理过期新闻...")
    
    if dry_run:
        stats = await cache.get_stats()
        news_stats = stats.get("news_stream", {})
        expired = news_stats.get("expired", 0)
        print(f"  将会清理 {expired} 条过期新闻")
        return expired
    
    deleted = await cache.clear_old_news()
    print(f"  已清理 {deleted} 条过期新闻")
    return deleted


async def cleanup_reference(cache, dry_run: bool = False) -> int:
    """清理参考数据类别"""
    print("\n📖 清理参考数据类别...")
    
    if dry_run:
        stats = await cache.get_stats()
        category_stats = stats.get("by_category", {})
        ref_count = category_stats.get(DataCategory.REFERENCE_DATA.value, {}).get("total", 0)
        print(f"  将会清理 {ref_count} 条参考数据")
        return ref_count
    
    deleted = await cache.clear_category(DataCategory.REFERENCE_DATA)
    print(f"  已清理 {deleted} 条参考数据")
    return deleted


async def cleanup_all(cache, dry_run: bool = False):
    """清理所有缓存"""
    print("\n⚠️  清理所有缓存...")
    
    if dry_run:
        stats = await cache.get_stats()
        total = stats.get("total", 0)
        news_total = stats.get("news_stream", {}).get("total_news", 0)
        print(f"  将会清理 {total} 条缓存和 {news_total} 条新闻")
        return
    
    for category in DataCategory:
        if category != DataCategory.REFERENCE_DATA:
            await cache.clear_category(category)
    
    await cache.cleanup_lru(0)
    print("  已清理所有缓存")


if __name__ == "__main__":
    asyncio.run(run_cleanup())
