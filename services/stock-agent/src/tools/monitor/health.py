"""
系统健康检查模块
"""

import asyncio
import sys
import aiosqlite
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))


async def run_health_check():
    """运行系统健康检查"""
    print("\n" + "="*60)
    print("🏥 系统健康检查")
    print("="*60)
    
    issues = []
    
    cache_result = await check_cache_health()
    if cache_result["status"] != "ok":
        issues.extend(cache_result["issues"])
    print_cache_health_result(cache_result)
    
    api_result = await check_api_protection()
    if api_result["status"] != "ok":
        issues.extend(api_result["issues"])
    print_api_protection_result(api_result)
    
    circuit_result = await check_circuit_breakers()
    if circuit_result["status"] != "ok":
        issues.extend(circuit_result["issues"])
    print_circuit_breaker_result(circuit_result)
    
    print("\n" + "="*60)
    if issues:
        print(f"⚠️  发现 {len(issues)} 个问题:")
        for i, issue in enumerate(issues, 1):
            print(f"  {i}. {issue}")
        print("\n状态: ❌ 不健康")
    else:
        print("状态: ✅ 健康")
    print("="*60)


async def check_cache_health() -> dict:
    """检查缓存健康状态"""
    issues = []
    cache_path = Path(__file__).parent.parent / "data" / "unified_cache.db"
    
    if not cache_path.exists():
        issues.append("缓存数据库不存在")
        return {"status": "error", "issues": issues}
    
    try:
        async with aiosqlite.connect(str(cache_path)) as db:
            cursor = await db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
            tables = [row[0] for row in await cursor.fetchall()]
            
            if "unified_cache" not in tables:
                issues.append("统一缓存表不存在")
            
            if "news_stream" not in tables:
                issues.append("新闻流表不存在")
            
            cursor = await db.execute("PRAGMA integrity_check")
            integrity = (await cursor.fetchone())[0]
            if integrity != "ok":
                issues.append(f"数据库完整性检查失败: {integrity}")
            
            cursor = await db.execute("PRAGMA quick_check")
            quick_check = (await cursor.fetchone())[0]
            if quick_check != "ok":
                issues.append(f"快速检查失败: {quick_check}")
    
    except Exception as e:
        issues.append(f"缓存数据库检查失败: {str(e)}")
        return {"status": "error", "issues": issues}
    
    return {
        "status": "ok" if not issues else "warning",
        "issues": issues,
        "tables": tables
    }


async def check_api_protection() -> dict:
    """检查API保护状态"""
    issues = []
    
    try:
        from src.tools.api_protection import APIProtection
        
        protection = APIProtection.get_instance()
        stats = await protection.get_source_stats()
        
        if not stats:
            issues.append("暂无API调用记录")
        
        for source, data in stats.items():
            if data.get("failure_rate", 0) > 0.3:
                issues.append(f"数据源 {source} 失败率过高: {data['failure_rate']*100:.1f}%")
    
    except Exception as e:
        issues.append(f"API保护检查失败: {str(e)}")
        return {"status": "error", "issues": issues}
    
    return {
        "status": "ok" if not issues else "warning",
        "issues": issues,
        "stats": stats
    }


async def check_circuit_breakers() -> dict:
    """检查熔断器状态"""
    issues = []
    open_breakers = []
    
    try:
        from src.tools.api_protection import APIProtection, CircuitState
        
        protection = APIProtection.get_instance()
        
        for source, breaker in protection.breakers.items():
            state = breaker.state
            if state == CircuitState.OPEN:
                open_breakers.append(source)
                issues.append(f"数据源 {source} 熔断器已打开")
            elif state == CircuitState.HALF_OPEN:
                issues.append(f"数据源 {source} 熔断器处于半开状态")
    
    except Exception as e:
        issues.append(f"熔断器检查失败: {str(e)}")
        return {"status": "error", "issues": issues}
    
    return {
        "status": "ok" if not issues else "warning",
        "issues": issues,
        "open_breakers": open_breakers
    }


def print_cache_health_result(result: dict):
    """打印缓存健康检查结果"""
    print("\n📦 缓存数据库:")
    print(f"  状态: {'✅ 正常' if result['status'] == 'ok' else '⚠️  异常'}")
    if "tables" in result:
        print(f"  表: {', '.join(result['tables'])}")


def print_api_protection_result(result: dict):
    """打印API保护检查结果"""
    print("\n🛡️  API保护:")
    print(f"  状态: {'✅ 正常' if result['status'] == 'ok' else '⚠️  异常'}")
    if "stats" in result and result["stats"]:
        print("  数据源统计:")
        for source, data in result["stats"].items():
            failure_rate = data.get("failure_rate", 0) * 100
            status = "✅" if failure_rate < 20 else "⚠️" if failure_rate < 50 else "❌"
            print(f"    {status} {source}: 失败率 {failure_rate:.1f}% (调用 {data.get('total', 0)} 次)")


def print_circuit_breaker_result(result: dict):
    """打印熔断器检查结果"""
    print("\n🔌 熔断器:")
    print(f"  状态: {'✅ 正常' if result['status'] == 'ok' else '⚠️  异常'}")
    if result.get("open_breakers"):
        print(f"  已打开: {', '.join(result['open_breakers'])}")


if __name__ == "__main__":
    asyncio.run(run_health_check())
