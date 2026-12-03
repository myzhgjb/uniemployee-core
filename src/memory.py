"""长期记忆：按员工 ID 隔离的 key-value 存储。

不同员工之间的记忆完全隔离，避免"串记忆"造成的隐私与正确性问题。
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class MemoryStore:
    """员工记忆仓库：{employee_id: {key: value}}。"""

    namespaces: dict[str, dict[str, str]] = field(default_factory=dict)

    def remember(self, employee_id: str, key: str, value: str) -> None:
        self.namespaces.setdefault(employee_id, {})[key] = value

    def recall(self, employee_id: str, key: str, default: str = "") -> str:
        return self.namespaces.get(employee_id, {}).get(key, default)

    def forget(self, employee_id: str, key: str) -> bool:
        ns = self.namespaces.get(employee_id, {})
        if key not in ns:
            return False
        del ns[key]
        return True

    def namespace(self, employee_id: str) -> dict[str, str]:
        """返回该员工记忆的副本，避免外部修改内部状态。"""
        return dict(self.namespaces.get(employee_id, {}))

    def stats(self) -> dict[str, int]:
        return {eid: len(ns) for eid, ns in self.namespaces.items()}
