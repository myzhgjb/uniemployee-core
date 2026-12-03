"""简易知识库：文档存取与关键词检索。

真实平台会接向量数据库做语义检索；这里用可解释的词频打分，
保证离线可跑、结果可断言。
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field


@dataclass
class Document:
    """一条知识文档。"""

    doc_id: str
    title: str
    content: str
    tags: set[str] = field(default_factory=set)
    created_at: float = field(default_factory=time.time)


class KnowledgeStore:
    """内存知识库：添加、读取、按关键词检索。"""

    def __init__(self) -> None:
        self.documents: dict[str, Document] = {}

    def add(self, doc_id: str, title: str, content: str, tags: set[str] | None = None) -> Document:
        """添加或覆盖一篇文档。"""
        doc = Document(doc_id=doc_id, title=title, content=content, tags=set(tags or set()))
        self.documents[doc_id] = doc
        return doc

    @staticmethod
    def _terms(query: str) -> list[str]:
        """把查询切成词：英文按空格，中文按 2 字滑动窗口。"""
        tokens = re.findall(r"[a-zA-Z0-9]+", query)
        chinese = re.findall(r"[\u4e00-\u9fff]+", query)
        for chunk in chinese:
            tokens.extend(chunk[i:i + 2] for i in range(len(chunk) - 1))
            if len(chunk) == 1:
                tokens.append(chunk)
        return [t.lower() for t in tokens if t]

    def search(self, query: str, top_k: int = 3) -> list[dict]:
        """按命中词数打分排序，返回带 score 的文档列表。"""
        terms = self._terms(query)
        if not terms:
            return []
        scored: list[dict] = []
        for doc in self.documents.values():
            haystack = f"{doc.title} {doc.content} {' '.join(doc.tags)}".lower()
            score = sum(1 for t in terms if t in haystack)
            if score:
                scored.append({"doc": doc, "score": score})
        scored.sort(key=lambda item: (-item["score"], item["doc"].doc_id))
        return [
            dict(doc_id=d.doc_id, title=d.title, content=d.content,
                 tags=sorted(d.tags), score=s)
            for d, s in ((i["doc"], i["score"]) for i in scored[:top_k])
        ]

    def size(self) -> int:
        return len(self.documents)
