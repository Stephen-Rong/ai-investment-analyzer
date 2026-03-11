"""
监控模块 - CLI工具入口
"""

import sys
import argparse
import asyncio
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))


def main():
    parser = argparse.ArgumentParser(description="统一缓存监控系统")
    subparsers = parser.add_subparsers(dest="command", help="可用命令")
    
    subparsers.add_parser("stats", help="查看缓存统计")
    subparsers.add_parser("health", help="系统健康检查")
    subparsers.add_parser("apis", help="API调用状态")
    subparsers.add_parser("sources", help="数据源健康检查")
    subparsers.add_parser("alerts", help="查看当前告警")
    subparsers.add_parser("cleanup", help="清理过期缓存")
    
    args = parser.parse_args()
    
    if args.command == "stats":
        from .stats import print_cache_stats
        asyncio.run(print_cache_stats())
    elif args.command == "health":
        from .health import run_health_check
        asyncio.run(run_health_check())
    elif args.command == "apis":
        from .api_status import print_api_status
        asyncio.run(print_api_status())
    elif args.command == "sources":
        from .api_status import check_data_source_health
        asyncio.run(check_data_source_health())
    elif args.command == "alerts":
        from .alerts import check_alerts
        asyncio.run(check_alerts())
    elif args.command == "cleanup":
        from .cleanup import run_cleanup
        asyncio.run(run_cleanup())
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
