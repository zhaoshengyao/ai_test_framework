"""
断点续跑与状态快照
==================
Agent 中断后可从断点恢复执行

设计思路：
1. 每完成一个阶段，自动保存状态快照到 JSON
2. 快照包含：WorkingData、步骤记录、计划、记忆摘要
3. 重启时加载最近快照，从断点继续
4. 支持 rollback：回退到指定阶段重新执行
5. 快照是增量的（只保存变化），定期压缩

快照文件格式：
  output/checkpoints/
    checkpoint_001.json  (S1完成)
    checkpoint_002.json  (S2完成)
    ...
    latest.json          (最新快照的软链接/副本)
"""

import json
import logging
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Optional
from datetime import datetime

logger = logging.getLogger(__name__)


@dataclass
class CheckpointMeta:
    """快照元数据"""
    checkpoint_id: str       # 快照 ID
    task: str                # 任务描述
    completed_stages: list   # 已完成阶段
    current_stage: str       # 当前阶段
    step_count: int          # 已执行步数
    total_tokens: int        # 已消耗 Token
    timestamp: str           # 保存时间
    duration_seconds: float  # 已运行时长
    mock_mode: bool          # 是否模拟模式
    config_path: str         # 配置文件路径


class CheckpointManager:
    """
    快照管理器
    
    负责：
    1. 保存/加载状态快照
    2. 列出可用快照
    3. 回退到指定快照
    4. 清理旧快照
    """
    
    def __init__(self, output_dir: str = "./output/checkpoints"):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self._counter = 0
    
    def save(
        self,
        task: str,
        working_data: Any,
        steps: list,
        plan: Any = None,
        completed_stages: set = None,
        current_stage: str = "",
        total_tokens: int = 0,
        duration_seconds: float = 0,
        mock_mode: bool = False,
        config_path: str = "",
        errors: list = None,
    ) -> str:
        """
        保存快照
        
        Returns:
            快照文件路径
        """
        self._counter += 1
        checkpoint_id = f"checkpoint_{self._counter:03d}"
        
        # 元数据
        meta = CheckpointMeta(
            checkpoint_id=checkpoint_id,
            task=task,
            completed_stages=sorted(completed_stages or []),
            current_stage=current_stage,
            step_count=len(steps),
            total_tokens=total_tokens,
            timestamp=datetime.now().isoformat(),
            duration_seconds=round(duration_seconds, 2),
            mock_mode=mock_mode,
            config_path=config_path,
        )
        
        # 步骤记录（精简版）
        steps_data = []
        for s in steps:
            step_dict = {
                "step": getattr(s, "step", 0),
                "thought": getattr(s, "thought", "")[:200],
                "action": getattr(s, "action", ""),
                "observation": getattr(s, "observation", "")[:300],
            }
            steps_data.append(step_dict)
        
        # WorkingData 序列化
        wd_data = self._serialize_working_data(working_data)
        
        # 组装快照
        snapshot = {
            "meta": asdict(meta),
            "working_data": wd_data,
            "steps": steps_data,
            "errors": errors or [],
        }
        
        # 计划（如果有）
        if plan:
            snapshot["plan"] = {
                "task": getattr(plan, "task", ""),
                "strategy": getattr(plan, "strategy", ""),
                "steps": [
                    {
                        "id": getattr(s, "id", ""),
                        "tool": getattr(s, "tool", ""),
                        "status": getattr(s, "status", ""),
                        "result_summary": getattr(s, "result_summary", ""),
                    }
                    for s in getattr(plan, "steps", [])
                ],
            }
        
        # 写入文件
        filepath = self.output_dir / f"{checkpoint_id}.json"
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(snapshot, f, ensure_ascii=False, indent=2)
        
        # 更新 latest 副本
        latest_path = self.output_dir / "latest.json"
        with open(latest_path, "w", encoding="utf-8") as f:
            json.dump(snapshot, f, ensure_ascii=False, indent=2)
        
        logger.info(f"快照已保存: {filepath} (阶段: {meta.completed_stages})")
        return str(filepath)
    
    def load(self, checkpoint_path: str = "") -> Optional[dict]:
        """
        加载快照
        
        Args:
            checkpoint_path: 快照路径。为空则加载 latest
            
        Returns:
            快照数据 dict，失败返回 None
        """
        if checkpoint_path:
            filepath = Path(checkpoint_path)
        else:
            filepath = self.output_dir / "latest.json"
        
        if not filepath.exists():
            logger.warning(f"快照不存在: {filepath}")
            return None
        
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError) as e:
            logger.error(f"快照加载失败: {e}")
            return None
    
    def list_checkpoints(self) -> list[dict]:
        """列出所有可用快照"""
        checkpoints = []
        for f in sorted(self.output_dir.glob("checkpoint_*.json")):
            try:
                with open(f, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                    meta = data.get("meta", {})
                    checkpoints.append({
                        "file": str(f),
                        "id": meta.get("checkpoint_id", ""),
                        "completed_stages": meta.get("completed_stages", []),
                        "current_stage": meta.get("current_stage", ""),
                        "step_count": meta.get("step_count", 0),
                        "timestamp": meta.get("timestamp", ""),
                    })
            except (json.JSONDecodeError, IOError):
                continue
        
        return checkpoints
    
    def get_latest(self) -> Optional[dict]:
        """获取最新快照"""
        return self.load()
    
    def has_checkpoint(self) -> bool:
        """是否有可用快照"""
        latest = self.output_dir / "latest.json"
        return latest.exists()
    
    def get_resume_stage(self, snapshot: dict) -> str:
        """
        从快照推断应该从哪个阶段恢复
        
        Returns:
            需要恢复执行的阶段名（如 "S5"）
        """
        if not snapshot:
            return "S1"
        
        completed = snapshot.get("meta", {}).get("completed_stages", [])
        
        # 按阶段顺序找第一个未完成的
        all_stages = ["S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9", "S10"]
        for stage in all_stages:
            if stage not in completed:
                return stage
        
        return "S10"  # 全部完成
    
    def restore_working_data(self, snapshot: dict, target: Any) -> None:
        """
        从快照恢复 WorkingData 到目标对象
        
        Args:
            snapshot: 加载的快照数据
            target: WorkingData 实例
        """
        wd_data = snapshot.get("working_data", {})
        
        for key, value in wd_data.items():
            if hasattr(target, key):
                try:
                    setattr(target, key, value)
                except (AttributeError, TypeError) as e:
                    logger.warning(f"恢复 WorkingData.{key} 失败: {e}")
    
    def cleanup(self, keep_count: int = 10) -> int:
        """
        清理旧快照，只保留最近的 N 个
        
        Returns:
            删除的快照数量
        """
        checkpoints = sorted(self.output_dir.glob("checkpoint_*.json"))
        if len(checkpoints) <= keep_count:
            return 0
        
        to_delete = checkpoints[:-keep_count]
        deleted = 0
        for f in to_delete:
            try:
                f.unlink()
                deleted += 1
            except IOError:
                continue
        
        logger.info(f"清理旧快照: 删除 {deleted} 个，保留 {keep_count} 个")
        return deleted
    
    def _serialize_working_data(self, wd: Any) -> dict:
        """序列化 WorkingData"""
        if wd is None:
            return {}
        
        result = {}
        # 遍历 WorkingData 的所有字段
        if hasattr(wd, '__dataclass_fields__'):
            for field_name in wd.__dataclass_fields__:
                value = getattr(wd, field_name, None)
                if value is not None:
                    result[field_name] = self._make_serializable(value)
        
        return result
    
    def _make_serializable(self, value: Any) -> Any:
        """将值转换为可序列化格式"""
        if value is None:
            return None
        if isinstance(value, (str, int, float, bool)):
            return value
        if isinstance(value, (list, tuple)):
            return [self._make_serializable(v) for v in value]
        if isinstance(value, dict):
            return {str(k): self._make_serializable(v) for k, v in value.items()}
        if isinstance(value, set):
            return sorted(list(value))
        if hasattr(value, '__dict__'):
            return {k: self._make_serializable(v) for k, v in value.__dict__.items() 
                    if not k.startswith('_')}
        return str(value)


class ResumeConfig:
    """断点续跑配置"""
    
    def __init__(
        self,
        enabled: bool = True,
        checkpoint_dir: str = "./output/checkpoints",
        auto_save: bool = True,         # 每个阶段完成后自动保存
        save_on_error: bool = True,      # 出错时也保存
        keep_checkpoints: int = 10,      # 保留的快照数量
    ):
        self.enabled = enabled
        self.checkpoint_dir = checkpoint_dir
        self.auto_save = auto_save
        self.save_on_error = save_on_error
        self.keep_checkpoints = keep_checkpoints
