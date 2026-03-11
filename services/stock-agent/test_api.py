#!/usr/bin/env python3
"""
测试 Stock Agent API
"""

import asyncio
import aiohttp
import json
import time

async def test_api():
    """测试API端点"""
    
    # API端点
    url = "http://localhost:8081/api/stock-agents/chat"
    
    # 测试数据
    test_cases = [
        {
            "name": "快速分析",
            "data": {
                "message": "快速分析贵州茅台（600519.SH）",
                "session_id": f"test_quick_{int(time.time())}",
                "user_id": "test_user_001"
            }
        },
        {
            "name": "简单分析", 
            "data": {
                "message": "简单分析宁德时代（300750.SZ）",
                "session_id": f"test_simple_{int(time.time())}",
                "user_id": "test_user_002"
            }
        },
        {
            "name": "详细分析",
            "data": {
                "message": "详细分析招商银行（600036.SH）",
                "session_id": f"test_detailed_{int(time.time())}",
                "user_id": "test_user_003"
            }
        }
    ]
    
    async with aiohttp.ClientSession() as session:
        for test_case in test_cases:
            print(f"\n{'='*60}")
            print(f"测试: {test_case['name']}")
            print(f"请求: {test_case['data']['message']}")
            print(f"Session ID: {test_case['data']['session_id']}")
            print(f"{'='*60}")
            
            try:
                # 发送请求（设置较短的超时时间，避免长时间等待）
                async with session.post(
                    url,
                    json=test_case['data'],
                    headers={"Content-Type": "application/json"},
                    timeout=aiohttp.ClientTimeout(total=30)  # 30秒超时
                ) as response:
                    if response.status == 200:
                        result = await response.json()
                        print(f"状态: {result.get('status', 'unknown')}")
                        print(f"响应: {result.get('response', '')[:200]}...")
                    else:
                        print(f"HTTP错误: {response.status}")
                        text = await response.text()
                        print(f"错误信息: {text[:200]}")
                        
            except asyncio.TimeoutError:
                print("请求超时 (30秒)")
                print("说明: Stock Agent分析需要较长时间，这是正常的")
            except Exception as e:
                print(f"请求失败: {str(e)}")

async def test_health():
    """测试健康检查"""
    print(f"\n{'='*60}")
    print("测试健康检查")
    print(f"{'='*60}")
    
    async with aiohttp.ClientSession() as session:
        try:
            async with session.get(
                "http://localhost:8081/health",
                timeout=5
            ) as response:
                if response.status == 200:
                    result = await response.json()
                    print(f"服务状态: {result.get('status', 'unknown')}")
                    print(f"服务描述: {result.get('description', '')}")
                    print(f"Agent数量: {result.get('agents', 0)}")
                else:
                    print(f"健康检查失败: {response.status}")
        except Exception as e:
            print(f"健康检查失败: {str(e)}")

async def main():
    """主函数"""
    print("开始测试 Stock Agent API")
    print(f"时间: {time.strftime('%Y-%m-%d %H:%M:%S')}")
    
    # 测试健康检查
    await test_health()
    
    # 测试API端点
    await test_api()
    
    print(f"\n{'='*60}")
    print("测试完成")
    print("注意: Stock Agent分析可能需要10-20分钟完成")
    print("超时是正常的，表示分析正在进行中")

if __name__ == "__main__":
    asyncio.run(main())