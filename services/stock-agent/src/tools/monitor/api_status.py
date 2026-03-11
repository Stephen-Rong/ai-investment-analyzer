"""
API状态监控模块
"""

import asyncio
import sys
import time
import requests
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent.parent.parent))


async def check_data_source_health():
    """检查数据源健康状态"""
    print("\n" + "="*60)
    print("🔍 数据源健康检查")
    print("="*60)
    
    sources = {
        "RSSHub": "http://localhost:1200",
        "Baostock": "http://data.baostock.com",
    }
    
    results = []
    
    for name, url in sources.items():
        try:
            start = time.time()
            response = requests.get(url, timeout=5)
            duration = time.time() - start
            
            if response.status_code == 200:
                status = "✅ 健康"
                results.append((name, True, duration, None))
            else:
                status = f"⚠️ 异常 ({response.status_code})"
                results.append((name, False, duration, f"HTTP {response.status_code}"))
        except Exception as e:
            results.append((name, False, 0, str(e)[:50]))
    
    print(f"\n{'数据源':<15} {'状态':<20} {'响应时间':>12}")
    print("-"*50)
    
    for name, healthy, duration, error in results:
        if healthy:
            print(f"{name:<15} ✅ 健康           {duration:>11.2f}s")
        else:
            print(f"{name:<15} ❌ 失败: {error}")
    
    print("\n" + "="*60)


async def print_api_status():
    """打印API调用状态"""
    print("\n" + "="*60)
    print("📡 API调用状态")
    print("="*60)
    
    try:
        from src.tools.api_protection import APIProtection
        
        protection = APIProtection.get_instance()
        stats = await protection.get_source_stats()
        
        if not stats:
            print("\n暂无API调用记录")
            print("="*60)
            return
        
        print(f"\n共监控 {len(stats)} 个数据源:\n")
        print(f"{'数据源':<15} {'调用次数':>10} {'成功':>10} {'失败':>10} {'失败率':>10} {'平均耗时':>12}")
        print("-"*70)
        
        total_calls = 0
        total_failures = 0
        
        for source, data in sorted(stats.items(), key=lambda x: x[1].get("total", 0), reverse=True):
            total = data.get("total", 0)
            success = data.get("success", 0)
            failure = data.get("failure", 0)
            failure_rate = data.get("failure_rate", 0) * 100
            avg_duration = data.get("avg_duration", 0)
            
            total_calls += total
            total_failures += failure
            
            status_icon = "✅" if failure_rate < 10 else "⚠️" if failure_rate < 30 else "❌"
            print(f"{status_icon} {source:<13} {total:>10} {success:>10} {failure:>10} {failure_rate:>9.1f}% {avg_duration:>11.2f}s")
            
            if data.get("last_error"):
                print(f"    最后错误: {data['last_error'][:60]}...")
        
        print("-"*70)
        overall_failure_rate = (total_failures / total_calls * 100) if total_calls > 0 else 0
        print(f"{'总计':<15} {total_calls:>10} {total_calls-total_failures:>10} {total_failures:>10} {overall_failure_rate:>9.1f}%")
        
        if stats:
            last_call_time = max(
                (data.get("last_call", 0) for data in stats.values()),
                default=0
            )
            if last_call_time > 0:
                last_call_str = datetime.fromtimestamp(last_call_time).strftime("%Y-%m-%d %H:%M:%S")
                print(f"\n最后调用: {last_call_str}")
        
    except Exception as e:
        print(f"\n获取API状态失败: {str(e)}")
    
    print("\n" + "="*60)


if __name__ == "__main__":
    asyncio.run(print_api_status())
