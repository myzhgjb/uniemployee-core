"""技能注册表：技能按名字 + 版本注册，支持版本选择与调用。

真实平台里技能是容器化的 HTTP 服务；这里用可调用的 Python 函数模拟，
保留"同名多版本、默认取最新版"的核心语义。
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass
class Skill:
    """一个技能版本。"""

    name: str
    version: str
    description: str
    handler: Callable[..., str]
    tags: set[str] = field(default_factory=set)
    calls: int = 0


def version_key(version: str) -> tuple[int, ...]:
    """把 '1.2.3' 转成可比较的元组，非法版本抛 ValueError。"""
    parts = version.split(".")
    if not parts or any(not part.isdigit() for part in parts):
        raise ValueError(f"版本号格式非法: {version}")
    return tuple(int(p) for p in parts)


class SkillRegistry:
    """技能注册中心：注册、按版本解析、调用统计。"""

    def __init__(self) -> None:
        self._skills: dict[str, dict[str, Skill]] = {}
        self._lock = threading.Lock()

    def register(self, name: str, version: str, description: str,
                 handler: Callable[..., str], tags: set[str] | None = None) -> Skill:
        version_key(version)  # 提前校验，避免坏版本进入注册表
        bucket = self._skills.setdefault(name, {})
        if version in bucket:
            raise ValueError(f"技能 {name} 的 {version} 版本已存在")
        skill = Skill(name, version, description, handler, set(tags or set()))
        bucket[version] = skill
        return skill

    def resolve(self, skill_name: str, version: str | None = None) -> Skill:
        """取指定版本；未指定时取语义化版本号最大的版本。"""
        bucket = self._skills.get(skill_name)
        if not bucket:
            raise KeyError(f"技能不存在: {skill_name}")
        if version is not None:
            if version not in bucket:
                raise KeyError(f"技能 {skill_name} 无 {version} 版本")
            return bucket[version]
        return max(bucket.values(), key=lambda s: version_key(s.version))

    def invoke(self, skill_name: str, version: str | None = None, **kwargs) -> str:
        """调用技能，返回字符串结果，并累计调用次数。"""
        skill = self.resolve(skill_name, version)
        result = skill.handler(**kwargs)
        with self._lock:
            skill.calls += 1
        return str(result)

    def versions(self, name: str) -> list[str]:
        bucket = self._skills.get(name, {})
        return sorted(bucket, key=version_key)

    def names(self) -> list[str]:
        return list(self._skills)

    def stats(self) -> dict[str, int]:
        return {
            name: sum(s.calls for s in bucket.values())
            for name, bucket in self._skills.items()
        }
