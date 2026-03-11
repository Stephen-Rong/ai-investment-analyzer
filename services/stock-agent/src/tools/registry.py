"""工具注册表 - 复用 LangChain 内置工具"""

import os
from typing import Dict, List, Set, Optional, Any
from pathlib import Path

from langchain_core.tools import BaseTool, tool


class ToolRegistry:
    """
    工具注册表 - 复用 LangChain 内置工具
    
    复用的 LangChain 内置工具：
    - ShellTool: 执行 shell 命令
    - PythonREPLTool: 执行 Python 代码
    - ReadFileTool: 读取文件
    - WriteFileTool: 写入文件
    """
    
    def __init__(self, base_path: str = "data/projects"):
        self.base_path = Path(base_path)
        self.base_path.mkdir(parents=True, exist_ok=True)
        
        self.tools: Dict[str, BaseTool] = {}
        self.tool_tags: Dict[str, Set[str]] = {}
        
        self._register_builtin_tools()
    
    def _register_builtin_tools(self):
        """注册 LangChain 内置工具"""
        
        # 1. Shell 工具 - 来自 langchain_community
        try:
            from langchain_community.tools import ShellTool
            shell_tool = ShellTool()
            self.register(shell_tool, {"shell", "execute", "bash"})
        except ImportError:
            pass
        
        # 2. Python REPL 工具 - 来自 langchain_experimental
        try:
            from langchain_experimental.tools import PythonREPLTool
            python_tool = PythonREPLTool()
            self.register(python_tool, {"python", "execute", "code", "run_code"})
        except ImportError:
            pass
        
        # 3. 自定义沙箱执行工具
        self._register_sandbox_tools()
        
        # 4. 自定义文件工具 (LangChain 没有完全匹配的)
        self._register_file_tools()
        
        # 4. Git 工具
        self._register_git_tools()
        
        # 5. 网络搜索工具
        self._register_web_tools()
        
        # 6. 通知工具
        self._register_notify_tools()
        
        # 7. 股票数据工具
        self._register_stock_tools()
        
        # 8. 财务分析工具
        self._register_finance_tools()
        
        # 9. 报告生成工具
        self._register_report_tools()
        
        # 10. 技术分析工具
        self._register_technical_tools()
    
    def _register_sandbox_tools(self):
        """注册沙箱执行工具"""
        import subprocess
        import tempfile
        import os
        
        @tool
        def run_code(code: str, language: str = "python") -> str:
            """在沙箱中执行代码（支持 Python/Bash）"""
            if language == "python":
                with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
                    f.write(code)
                    temp_file = f.name
                
                try:
                    result = subprocess.run(
                        ["python3", temp_file],
                        capture_output=True, text=True, timeout=30,
                        env={**os.environ, "PYTHONPATH": ""}
                    )
                    output = result.stdout
                    if result.stderr:
                        output += f"\n错误: {result.stderr}"
                    return output or "执行完成，无输出"
                except subprocess.TimeoutExpired:
                    return "执行超时 (30秒)"
                except Exception as e:
                    return f"执行失败: {str(e)}"
                finally:
                    if os.path.exists(temp_file):
                        os.remove(temp_file)
            
            elif language == "bash":
                dangerous = ["rm -rf", "dd if=", ":(){:|:&};:", "mkfs", ">/dev/sda"]
                for d in dangerous:
                    if d in code:
                        return f"禁止执行危险命令: {d}"
                
                try:
                    result = subprocess.run(
                        code, shell=True, capture_output=True, text=True, timeout=30
                    )
                    return result.stdout or result.stderr
                except subprocess.TimeoutExpired:
                    return "执行超时 (30秒)"
                except Exception as e:
                    return f"执行失败: {str(e)}"
            else:
                return f"不支持的语言: {language}"
        
        self.register(run_code, {"execute", "code", "sandbox", "run_code"})
    
    def _register_file_tools(self):
        """注册文件操作工具"""
        
        @tool
        def read_file(file_path: str) -> str:
            """读取文件内容"""
            full_path = self.base_path / file_path
            if not full_path.exists():
                return f"文件不存在: {file_path}"
            with open(full_path, 'r', encoding='utf-8') as f:
                return f.read()
        
        @tool
        def write_file(file_path: str, content: str) -> str:
            """写入文件"""
            full_path = self.base_path / file_path
            full_path.parent.mkdir(parents=True, exist_ok=True)
            with open(full_path, 'w', encoding='utf-8') as f:
                f.write(content)
            return f"文件已写入: {file_path}"
        
        @tool
        def edit_file(file_path: str, old_string: str, new_string: str) -> str:
            """编辑文件 - 替换指定内容"""
            full_path = self.base_path / file_path
            if not full_path.exists():
                return f"文件不存在: {file_path}"
            
            with open(full_path, 'r', encoding='utf-8') as f:
                content = f.read()
            
            if old_string not in content:
                return f"未找到要替换的内容: {old_string[:50]}..."
            
            new_content = content.replace(old_string, new_string)
            
            with open(full_path, 'w', encoding='utf-8') as f:
                f.write(new_content)
            
            return f"文件已更新: {file_path}"
        
        @tool
        def list_files(dir_path: str = "") -> str:
            """列出目录内容"""
            full_path = self.base_path / dir_path
            if not full_path.exists():
                return f"目录不存在: {dir_path}"
            items = []
            for item in sorted(full_path.iterdir()):
                item_type = "目录" if item.is_dir() else "文件"
                items.append(f"{item.name} ({item_type})")
            return "\n".join(items) if items else "目录为空"
        
        @tool
        def search_in_files(query: str, pattern: str = "*.py") -> str:
            """在文件中搜索内容"""
            import fnmatch
            results = []
            for file_path in self.base_path.rglob(pattern):
                try:
                    with open(file_path, 'r', encoding='utf-8') as f:
                        for line_num, line in enumerate(f, 1):
                            if query.lower() in line.lower():
                                relative_path = file_path.relative_to(self.base_path)
                                results.append(f"{relative_path}:{line_num}: {line.strip()}")
                except:
                    continue
            return "\n".join(results[:50]) if results else "未找到匹配内容"
        
        self.register(read_file, {"file", "read"})
        self.register(write_file, {"file", "write"})
        self.register(edit_file, {"file", "edit", "code"})
        self.register(list_files, {"file", "directory"})
        self.register(search_in_files, {"search", "code"})
        
        @tool
        def grep(pattern: str, path: str = ".") -> str:
            """在文件中搜索匹配的文本"""
            import subprocess
            try:
                result = subprocess.run(
                    ["grep", "-rn", pattern, path, "--include=*.py"],
                    capture_output=True, text=True, timeout=30
                )
                if result.stdout:
                    lines = result.stdout.strip().split("\n")[:50]
                    return "\n".join(lines)
                return f"未找到匹配: {pattern}"
            except Exception as e:
                return f"搜索失败: {str(e)}"
        
        @tool
        def lint(path: str = ".") -> str:
            """运行代码检查 (ruff)"""
            import subprocess
            try:
                result = subprocess.run(
                    ["ruff", "check", path],
                    capture_output=True, text=True, timeout=60
                )
                return result.stdout or result.stderr or "检查完成，无问题"
            except FileNotFoundError:
                return "请安装 ruff: pip install ruff"
            except Exception as e:
                return f"检查失败: {str(e)}"
        
        @tool
        def pytest(path: str = "tests/", verbose: bool = True) -> str:
            """运行测试 (pytest)"""
            import subprocess
            cmd = ["pytest", path]
            if verbose:
                cmd.append("-v")
            try:
                result = subprocess.run(
                    cmd, capture_output=True, text=True, timeout=120
                )
                return result.stdout + result.stderr
            except FileNotFoundError:
                return "请安装 pytest: pip install pytest"
            except Exception as e:
                return f"测试失败: {str(e)}"
        
        self.register(grep, {"search", "code", "grep"})
        self.register(lint, {"analyze", "quality", "lint"})
        self.register(pytest, {"test", "quality", "pytest"})
    
    def _register_git_tools(self):
        """注册 Git 工具"""
        import subprocess
        
        @tool
        def git_status() -> str:
            """查看 Git 状态"""
            try:
                result = subprocess.run(
                    ["git", "status"],
                    capture_output=True, text=True, timeout=30
                )
                return result.stdout or "无仓库或无更改"
            except Exception as e:
                return f"Git 错误: {str(e)}"
        
        @tool
        def git_diff(file_path: str = "") -> str:
            """查看 Git 差异"""
            cmd = ["git", "diff"]
            if file_path:
                cmd.append(file_path)
            try:
                result = subprocess.run(
                    cmd, capture_output=True, text=True, timeout=30
                )
                return result.stdout or "无差异"
            except Exception as e:
                return f"Git 错误: {str(e)}"
        
        @tool
        def git_commit(message: str) -> str:
            """Git 提交（先 add 再 commit）"""
            try:
                subprocess.run(["git", "add", "-A"], capture_output=True, timeout=10)
                result = subprocess.run(
                    ["git", "commit", "-m", message],
                    capture_output=True, text=True, timeout=30
                )
                return result.stdout or result.stderr or "提交成功"
            except Exception as e:
                return f"提交失败: {str(e)}"
        
        @tool
        def git_branch() -> str:
            """查看 Git 分支"""
            try:
                result = subprocess.run(
                    ["git", "branch", "-a"],
                    capture_output=True, text=True, timeout=30
                )
                return result.stdout or "无仓库"
            except Exception as e:
                return f"Git 错误: {str(e)}"
        
        @tool
        def git_push(remote: str = "origin", branch: str = "") -> str:
            """Git 推送到远程"""
            cmd = ["git", "push", remote]
            if branch:
                cmd.append(branch)
            try:
                result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
                return result.stdout or result.stderr or "推送成功"
            except Exception as e:
                return f"推送失败: {str(e)}"
        
        self.register(git_status, {"git", "version", "status"})
        self.register(git_diff, {"git", "version", "diff"})
        self.register(git_commit, {"git", "version", "commit"})
        self.register(git_branch, {"git", "version", "branch"})
        self.register(git_push, {"git", "version", "push"})
    
    def _register_web_tools(self):
        """注册网络工具"""
        
        @tool
        def web_search(query: str, num_results: int = 5) -> str:
            """网络搜索"""
            try:
                from duckduckgo_search import DDGS
                with DDGS() as ddgs:
                    results = list(ddgs.text(query, max_results=num_results))
                if not results:
                    return "未找到相关结果"
                output = []
                for i, r in enumerate(results, 1):
                    output.append(f"{i}. {r.get('title', 'N/A')}")
                    output.append(f"   {r.get('href', 'N/A')}")
                    output.append(f"   {r.get('body', 'N/A')[:200]}...")
                return "\n".join(output)
            except ImportError:
                return "请安装 duckduckgo-search: pip install duckduckgo-search"
            except Exception as e:
                return f"搜索失败: {str(e)}"
        
        self.register(web_search, {"web", "search", "research"})
    
    def _register_stock_tools(self):
        """注册股票数据工具"""
        from .stock_data import (
            market_data_api,
            technical_data_api,
            financial_report_parser,
            news_crawler,
            data_validator,
            get_stock_history,
            search_stocks,
            extract_stock_info,
            kline_api,
            macro_data_api
        )
        
        self.register(market_data_api, {"stock", "market", "quote", "data"})
        self.register(technical_data_api, {"stock", "technical", "fund_flow", "margin", "data"})
        self.register(financial_report_parser, {"stock", "financial", "report", "data"})
        self.register(news_crawler, {"stock", "news", "sentiment", "data"})
        self.register(data_validator, {"stock", "validation", "data"})
        self.register(get_stock_history, {"stock", "history", "chart", "data"})
        self.register(search_stocks, {"stock", "search", "data"})
        self.register(extract_stock_info, {"stock", "analysis", "intent", "coordination"})
        self.register(kline_api, {"stock", "kline", "chart", "data"})
        self.register(macro_data_api, {"stock", "macro", "economic", "data"})
        
        from .cache_readers import (
            get_cached_market_data,
            get_cached_kline_daily,
            get_cached_kline_intraday,
            get_cached_financial_reports,
            get_cached_news,
            get_cached_macro_data,
            get_cached_reference_data
        )
        
        self.register(get_cached_market_data, {"stock", "cache", "market", "quote"})
        self.register(get_cached_kline_daily, {"stock", "cache", "kline", "daily"})
        self.register(get_cached_kline_intraday, {"stock", "cache", "kline", "intraday"})
        self.register(get_cached_financial_reports, {"stock", "cache", "financial", "report"})
        self.register(get_cached_news, {"stock", "cache", "news", "sentiment"})
        self.register(get_cached_macro_data, {"stock", "cache", "macro", "economic"})
        self.register(get_cached_reference_data, {"stock", "cache", "reference"})
        
        from .signal_evaluator import evaluate_signal_performance
        self.register(evaluate_signal_performance, {"stock", "backtest", "signal", "evaluation", "performance"})
    
    def _register_finance_tools(self):
        """注册财务分析工具"""
        from .cache_readers import (
            get_cached_financial_reports,
            get_cached_news
        )
        from .fetch_data import (
            fetch_financial_data,
            fetch_news
        )
        from .financial_data import (
            get_income_statement,
            get_balance_sheet,
            get_cash_flow,
            get_stock_info
        )
        from .financial_ratios import (
            calculate_financial_ratios,
            compare_financial_ratios
        )
        
        self.register(get_cached_financial_reports, {"finance", "cache", "fundamental"})
        self.register(get_cached_news, {"finance", "news", "cache", "fundamental"})
        self.register(fetch_financial_data, {"finance", "fetch", "data_collector", "fundamental"})
        self.register(fetch_news, {"finance", "news", "fetch", "data_collector", "fundamental"})
        self.register(get_income_statement, {"finance", "income", "fundamental", "statement"})
        self.register(get_balance_sheet, {"finance", "balance", "fundamental", "statement"})
        self.register(get_cash_flow, {"finance", "cash_flow", "fundamental", "statement"})
        self.register(get_stock_info, {"finance", "stock", "info", "fundamental"})
        self.register(calculate_financial_ratios, {"finance", "ratio", "fundamental", "analysis"})
        self.register(compare_financial_ratios, {"finance", "ratio", "compare", "fundamental"})

    def _register_report_tools(self):
        """注册报告生成工具"""
        from .report_tools import (
            generate_report,
            format_markdown,
            summarize_analysis,
            get_analysis_results_from_cache,
            get_agent_analysis_result,
            save_analysis_report,
            save_structured_report,
            get_report_history,
            search_reports,
            export_report,
            get_latest_report
        )
        
        self.register(generate_report, {"report", "generate", "documentation", "analysis"})
        self.register(format_markdown, {"report", "format", "markdown", "documentation"})
        self.register(summarize_analysis, {"report", "summary", "analysis", "aggregation"})
        self.register(get_analysis_results_from_cache, {"report", "cache", "analysis", "results"})
        self.register(get_agent_analysis_result, {"report", "cache", "agent", "analysis"})
        self.register(save_analysis_report, {"report", "save", "file", "export", "document"})
        self.register(save_structured_report, {"report", "save", "structured", "json", "database"})
        self.register(get_report_history, {"report", "history", "query", "database"})
        self.register(search_reports, {"report", "search", "query", "database"})
        self.register(export_report, {"report", "export", "file", "download"})
        self.register(get_latest_report, {"report", "latest", "query", "database"})
    
    def _register_technical_tools(self):
        """注册技术分析工具"""
        from .kline_cache import get_market_data
        from .technical_indicators import calculate_technical_indicators
        from .candle_patterns import detect_candle_patterns
        from .volume_price import analyze_volume_price
        from .chip_distribution import analyze_chip_distribution
        from .support_resistance import calculate_support_resistance
        
        # 原有工具（保留向后兼容）
        self.register(get_market_data, {"stock", "market", "kline", "technical", "data"})
        self.register(calculate_technical_indicators, {"stock", "indicator", "technical", "analysis"})
        self.register(detect_candle_patterns, {"stock", "pattern", "technical", "candle", "analysis"})
        self.register(analyze_volume_price, {"stock", "volume", "price", "technical", "analysis"})
        self.register(analyze_chip_distribution, {"stock", "chip", "distribution", "technical", "analysis"})
        self.register(calculate_support_resistance, {"stock", "support", "resistance", "technical", "analysis"})
        
        # 简化版工具（使用 symbol 参数，自动从缓存获取数据）
        from .technical_analysis_simple import (
            calculate_technical_indicators_for_symbol,
            detect_candle_patterns_for_symbol,
            analyze_volume_price_for_symbol,
            analyze_chip_distribution_for_symbol,
            calculate_support_resistance_for_symbol
        )
        
        self.register(calculate_technical_indicators_for_symbol, {"stock", "indicator", "technical", "analysis", "simple"})
        self.register(detect_candle_patterns_for_symbol, {"stock", "pattern", "technical", "candle", "analysis", "simple"})
        self.register(analyze_volume_price_for_symbol, {"stock", "volume", "price", "technical", "analysis", "simple"})
        self.register(analyze_chip_distribution_for_symbol, {"stock", "chip", "distribution", "technical", "analysis", "simple"})
        self.register(calculate_support_resistance_for_symbol, {"stock", "support", "resistance", "technical", "analysis", "simple"})
    
    def register(self, tool: BaseTool, tags: Set[str]):
        """注册工具"""
        self.tools[tool.name] = tool
        self.tool_tags[tool.name] = tags
    
    def get_tool(self, name: str) -> Optional[BaseTool]:
        """获取工具"""
        return self.tools.get(name)
    
    def get_tools(self, names: List[str]) -> List[BaseTool]:
        """获取多个工具"""
        return [self.tools[name] for name in names if name in self.tools]
    
    def get_all_tools(self) -> List[BaseTool]:
        """获取所有工具"""
        return list(self.tools.values())
    
    def match_by_capabilities(self, capabilities: List[str]) -> List[str]:
        """根据能力标签匹配工具"""
        matched = []
        required_tags = set(c.lower() for c in capabilities)
        for tool_name, tags in self.tool_tags.items():
            if tags & required_tags:
                matched.append(tool_name)
        return matched
    
    def list_all(self) -> List[Dict[str, Any]]:
        """列出所有工具"""
        return [
            {
                "name": name,
                "tags": list(tags),
                "description": self.tools[name].description
            }
            for name, tags in self.tool_tags.items()
        ]
