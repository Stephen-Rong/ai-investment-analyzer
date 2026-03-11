"""Team 通知推送器 - 移植自 dev-agent-team"""

import time
import logging
from typing import Dict, Any, Optional, List

logger = logging.getLogger(__name__)


class TeamNotifier:
    """Team 通知推送器"""
    
    def __init__(self, team_name: str, notification_config: Dict[str, Any]):
        self.team_name = team_name
        self.config = notification_config or {}
        self.start_time: Optional[float] = None
    
    def start_timer(self):
        self.start_time = time.time()
    
    def get_duration(self) -> float:
        if self.start_time is None:
            return 0
        return time.time() - self.start_time
    
    async def notify(
        self,
        event_type: str,
        source_chat_id: str = "",
        agent_name: Optional[str] = None,
        message: Optional[str] = None,
        duration: Optional[float] = None,
        **kwargs
    ):
        logger.info(f"[{self.team_name}] 通知事件: {event_type}, source_chat_id: {source_chat_id}, agent: {agent_name}")
        
        if not self.config.get("enabled", True):
            logger.info(f"[{self.team_name}] 通知已禁用")
            return
        
        events_config = self.config.get("events", {})
        if not events_config.get(event_type, True):
            logger.info(f"[{self.team_name}] 事件类型 {event_type} 已禁用")
            return
        
        targets = self._get_targets(source_chat_id, event_type)
        logger.info(f"[{self.team_name}] 通知目标: {targets}")
        if not targets:
            logger.info(f"[{self.team_name}] 无通知目标")
            return
        
        formatted_message = self._format_message(
            event_type=event_type,
            agent_name=agent_name,
            message=message,
            duration=duration or self.get_duration(),
            **kwargs
        )
        
        await self._send_to_chats(targets, formatted_message, event_type, **kwargs)
    
    def _get_targets(self, source_chat_id: str, event_type: Optional[str] = None) -> List[str]:
        targets = []
        
        # 检查是否推送到用户群，以及事件类型是否允许
        if self.config.get("reply_to_source", True) and source_chat_id:
            # 如果配置了 reply_to_source_events，则只推送这些事件到用户群
            reply_to_source_events = self.config.get("reply_to_source_events", [])
            logger.info(f"[{self.team_name}] 通知配置: reply_to_source_events={reply_to_source_events}, event_type={event_type}, source_chat_id={source_chat_id}")
            
            # 如果 reply_to_source_events 为空列表，推送所有事件
            # 如果 reply_to_source_events 不为空，只推送列表中的事件
            if not reply_to_source_events or (event_type and event_type in reply_to_source_events):
                targets.append(source_chat_id)
                logger.info(f"[{self.team_name}] 添加到用户群: {source_chat_id}")
        
        # 监控群推送所有事件
        status_chat_ids = self.config.get("status_chat_ids", [])
        logger.info(f"[{self.team_name}] 监控群: {status_chat_ids}")
        for chat_id in status_chat_ids:
            if chat_id not in targets:
                targets.append(chat_id)
        logger.info(f"[{self.team_name}] 最终目标: {targets}")
        return targets
    
    def _format_message(
        self,
        event_type: str,
        agent_name: Optional[str] = None,
        message: Optional[str] = None,
        duration: float = 0,
        **kwargs
    ) -> str:
        EVENT_EMOJIS = {
            "team_started": "🚀",
            "team_completed": "🎉",
            "agent_started": "🔄",
            "agent_completed": "✅",
            "agent_failed": "❌",
            "agent_handoff": "↗️",
        }
        emoji = EVENT_EMOJIS.get(event_type, "📢")
        
        if event_type == "team_started":
            return f"{emoji} **{self.team_name}** 开始处理\n📝 任务: {message}"
        
        elif event_type == "team_completed":
            lines = [f"{emoji} **{self.team_name}** 完成!"]
            if duration > 0:
                lines.append(f"⏱️ 总耗时: {self._format_duration(duration)}")
            if message:
                lines.append(f"📝 结果: {message}")
            if kwargs.get("agents_count"):
                lines.append(f"📊 共执行 {kwargs['agents_count']} 个 Agent")
            return "\n".join(lines)
        
        elif event_type == "agent_started":
            return f"{emoji} **{agent_name}** 开始执行..."
        
        elif event_type == "agent_completed":
            lines = [f"{emoji} **{agent_name}** 完成"]
            if duration > 0:
                lines.append(f"⏱️ 耗时: {self._format_duration(duration)}")
            return "\n".join(lines)
        
        elif event_type == "agent_failed":
            lines = [f"{emoji} **{agent_name}** 失败"]
            if message:
                lines.append(f"⚠️ 错误: {message}")
            return "\n".join(lines)
        
        elif event_type == "agent_handoff":
            from_agent = kwargs.get("from_agent", "")
            to_agent = kwargs.get("to_agent", "")
            return f"{emoji} **{from_agent}** → **{to_agent}**"
        
        return f"{emoji} {message}"
    
    def _format_duration(self, seconds: float) -> str:
        if seconds < 60:
            return f"{seconds:.0f}秒"
        minutes = seconds / 60
        return f"{minutes:.1f}分钟"
    
    def _format_message_for_monitor(
        self, base_message: str, event_type: str, **kwargs
    ) -> str:
        extra_info = []
        
        if kwargs.get("token_usage"):
            extra_info.append(f"🔤 Token: {kwargs['token_usage']}")
        if kwargs.get("model_used"):
            extra_info.append(f"🤖 模型: {kwargs['model_used']}")
        
        if event_type == "team_completed":
            agent_history = kwargs.get("agent_history", [])
            agent_outputs = kwargs.get("agent_outputs", {})
            if agent_history:
                details = []
                for agent_name in agent_history:
                    output = agent_outputs.get(agent_name, {})
                    status = output.get("status", "unknown")
                    duration = output.get("duration", 0)
                    details.append(f"{agent_name}: {status} ({duration:.1f}s)")
                if details:
                    extra_info.append(f"📊 Agents:\n" + "\n".join(f"  • {d}" for d in details))
        
        if extra_info:
            return f"{base_message}\n" + "\n".join(extra_info)
        return base_message
    
    async def _send_to_chats(
        self, chat_ids: List[str], message: str, event_type: str, **kwargs
    ):
        # 飞书通知已禁用
        pass
    
    def _clean_message(self, message: str) -> str:
        return message