"""
告警检查模块
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))


CACHE_HIT_RATE_THRESHOLD = 80.0
API_FAILURE_RATE_THRESHOLD = 20.0


async def check_alerts():
    """检查并显示当前告警"""
    print("\n" + "="*60)
    print("🔔 告警检查")
    print("="*60)
    
    alerts = []
    
    cache_alerts = await check_cache_alerts()
    alerts.extend(cache_alerts)
    
    api_alerts = await check_api_alerts()
    alerts.extend(api_alerts)
    
    circuit_alerts = await check_circuit_alerts()
    alerts.extend(circuit_alerts)
    
    print("\n告警阈值:")
    print(f"  - 缓存命中率 < {CACHE_HIT_RATE_THRESHOLD}%")
    print(f"  - API失败率 > {API_FAILURE_RATE_THRESHOLD}%")
    print("-"*60)
    
    if alerts:
        print(f"\n⚠️  发现 {len( alerts)} 个告警:\n")
        for i, alert in enumerate(alerts, 1):
            print(f"  {i}. [{alert['level']}] {alert['message']}")
    else:
        print("\n✅ 无告警 - 系统运行正常")
    
    print("\n" + "="*60)
    
    return alerts


async def check_cache_alerts() -> list:
    """检查缓存相关告警"""
    alerts = []
    
    try:
        from src.tools.unified_cache import get_unified_cache
        
        cache = get_unified_cache()
        stats = await cache.get_stats()
        
        total = stats.get("total", 0)
        valid = stats.get("valid", 0)
        
        if total > 0:
            hit_rate = (valid / total) * 100
            if hit_rate < CACHE_HIT_RATE_THRESHOLD:
                alerts.append({
                    "level": "WARNING",
                    "message": f"缓存命中率过低: {hit_rate:.1f}% (阈值: {CACHE_HIT_RATE_THRESHOLD}%)"
                })
        
        expired = stats.get("expired", 0)
        if expired > total * 0.5 and total > 100:
            alerts.append({
                "level": "INFO",
                "message": f"过期缓存较多: {expired}/{total} 条目"
            })
    
    except Exception as e:
        alerts.append({
            "level": "ERROR",
            "message": f"缓存检查失败: {str(e)}"
        })
    
    return alerts


async def check_api_alerts() -> list:
    """检查API调用相关告警"""
    alerts = []
    
    try:
        from src.tools.api_protection import APIProtection
        
        protection = APIProtection.get_instance()
        stats = await protection.get_source_stats()
        
        if not stats:
            return alerts
        
        for source, data in stats.items():
            total = data.get("total", 0)
            if total < 10:
                continue
            
            failure_rate = data.get("failure_rate", 0) * 100
            if failure_rate > API_FAILURE_RATE_THRESHOLD:
                alerts.append({
                    "level": "CRITICAL" if failure_rate > 50 else "WARNING",
                    "message": f"API失败率过高: {source} {failure_rate:.1f}% (阈值: {API_FAILURE_RATE_THRESHOLD}%)"
                })
    
    except Exception as e:
        alerts.append({
            "level": "ERROR",
            "message": f"API检查失败: {str(e)}"
        })
    
    return alerts


async def check_circuit_alerts() -> list:
    """检查熔断器告警"""
    alerts = []
    
    try:
        from src.tools.api_protection import APIProtection, CircuitState
        
        protection = APIProtection.get_instance()
        
        for source, breaker in protection.breakers.items():
            state = breaker.state
            if state == CircuitState.OPEN:
                alerts.append({
                    "level": "CRITICAL",
                    "message": f"熔断器已打开: {source}"
                })
            elif state == CircuitState.HALF_OPEN:
                alerts.append({
                    "level": "WARNING",
                    "message": f"熔断器处于半开状态: {source}"
                })
    
    except Exception as e:
        alerts.append({
            "level": "ERROR",
            "message": f"熔断器检查失败: {str(e)}"
        })
    
    return alerts


if __name__ == "__main__":
    asyncio.run(check_alerts())
