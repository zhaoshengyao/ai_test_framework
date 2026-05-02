"""
AI 测试框架 - 单元测试
=====================

核心模块的单元测试（不依赖 LLM API、不依赖目标系统）

运行方式：
    cd ai_test_framework
    python -m pytest tests/ -v

仅运行单元测试（跳过验证脚本）：
    python -m pytest tests/ -v --ignore=tests/verification/
"""

import sys
from pathlib import Path

# 确保项目根目录在 sys.path 中
project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))
