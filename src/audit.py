"""全链路审计：每一步操作都写入带哈希链的审计日志，可追溯、可验篡改。

每条记录包含序号、时间、操作者、动作、细节、结果与前一条记录的哈希。
修改任意历史记录都会导致 verify() 失败并定位到具体序号。
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Iterator
from dataclasses import asdict, dataclass


@dataclass
class AuditEntry:
    """一条不可抵赖的审计记录。"""

    seq: int
    ts: float
    employee: str
    action: str
    detail: str
    ok: bool
    prev_hash: str
    hash: str = ""


def _digest(entry: AuditEntry, prev_hash: str) -> str:
    """计算记录哈希：对业务字段的规范化 JSON + 前序哈希取 SHA-256。"""
    payload = asdict(entry)
    payload.pop("hash")
    payload.pop("prev_hash")
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False) + "|" + prev_hash
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


class AuditTrail:
    """只追加的审计日志。"""

    def __init__(self) -> None:
        self.records: list[AuditEntry] = []
        self._last_hash = "0" * 16

    def append(self, employee: str, action: str, detail: str, ok: bool = True) -> AuditEntry:
        entry = AuditEntry(
            seq=len(self.records) + 1, ts=time.time(), employee=employee,
            action=action, detail=detail, ok=ok, prev_hash=self._last_hash,
        )
        entry.hash = _digest(entry, entry.prev_hash)
        self.records.append(entry)
        self._last_hash = entry.hash
        return entry

    def query(self, employee: str | None = None, action: str | None = None,
              ok: bool | None = None) -> Iterator[AuditEntry]:
        """按条件过滤审计记录，保持原始顺序。"""
        for entry in self.records:
            if employee and entry.employee != employee:
                continue
            if action and entry.action != action:
                continue
            if ok is not None and entry.ok != ok:
                continue
            yield entry

    def verify(self) -> tuple[bool, int]:
        """校验整条哈希链，返回 (是否完整, 第一条被破坏的序号)。"""
        prev = "0" * 16
        for entry in self.records:
            expected = _digest(entry, prev)
            if entry.hash != expected or entry.prev_hash != prev:
                return False, entry.seq
            prev = entry.hash
        return True, 0

    def render(self) -> list[str]:
        """把审计链渲染成可读文本，供 CLI 与截图使用。"""
        return [
            f"#{e.seq:02d} [{e.action}] {e.employee}: {e.detail} ({'OK' if e.ok else 'FAIL'}) hash={e.hash}"
            for e in self.records
        ]

    def __len__(self) -> int:
        return len(self.records)
