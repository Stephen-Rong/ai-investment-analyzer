"""用户会话管理 - 存储用户 ID 映射"""

import os
import json
from typing import Optional, Dict
from pathlib import Path


class UserSessionManager:
    """用户会话管理器 - 管理 session_id 到 open_id 的映射"""
    
    def __init__(self, storage_path: str = "data/sessions"):
        self.storage_path = Path(storage_path)
        self.storage_path.mkdir(parents=True, exist_ok=True)
        self._sessions: Dict[str, Dict] = {}
        self._load()
    
    def _load(self):
        """加载会话数据"""
        sessions_file = self.storage_path / "sessions.json"
        if sessions_file.exists():
            try:
                with open(sessions_file, 'r', encoding='utf-8') as f:
                    self._sessions = json.load(f)
            except Exception as e:
                print(f"Failed to load sessions: {e}")
                self._sessions = {}
    
    def _save(self):
        """保存会话数据"""
        sessions_file = self.storage_path / "sessions.json"
        try:
            with open(sessions_file, 'w', encoding='utf-8') as f:
                json.dump(self._sessions, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"Failed to save sessions: {e}")
    
    def register_user(
        self,
        session_id: str,
        open_id: Optional[str] = None,
        user_id: Optional[str] = None,
        chat_id: Optional[str] = None,
    ):
        """注册用户会话"""
        if session_id not in self._sessions:
            self._sessions[session_id] = {}
        
        if open_id:
            self._sessions[session_id]['open_id'] = open_id
        if user_id:
            self._sessions[session_id]['user_id'] = user_id
        if chat_id:
            self._sessions[session_id]['chat_id'] = chat_id
        
        self._save()
    
    def get_open_id(self, session_id: str) -> Optional[str]:
        """获取用户的 open_id"""
        return self._sessions.get(session_id, {}).get('open_id')
    
    def get_chat_id(self, session_id: str) -> Optional[str]:
        """获取群聊 ID"""
        return self._sessions.get(session_id, {}).get('chat_id')
    
    def get_user_info(self, session_id: str) -> Dict:
        """获取用户信息"""
        return self._sessions.get(session_id, {})
    
    def list_sessions(self) -> Dict:
        """列出所有会话"""
        return self._sessions


_user_session_manager: Optional[UserSessionManager] = None


def get_user_session_manager() -> UserSessionManager:
    """获取全局用户会话管理器"""
    global _user_session_manager
    if _user_session_manager is None:
        _user_session_manager = UserSessionManager()
    return _user_session_manager
