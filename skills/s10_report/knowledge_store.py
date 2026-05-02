"""
S10.5 - 知识库管理器
====================
JSON持久化 + 标签倒排索引 + 全文搜索 + 引用关系 + 统计分析
"""

from dataclasses import dataclass, field
from typing import Optional
from pathlib import Path
import json
import time
import re


@dataclass
class KnowledgeEntry:
    """知识条目"""
    entry_id: str
    title: str
    content: str
    tags: list = field(default_factory=list)
    category: str = ""        # defect / pattern / best_practice / configuration / risk / lesson
    project: str = ""
    created_at: str = ""
    updated_at: str = ""
    references: list = field(default_factory=list)  # 引用的其他条目ID
    severity: str = ""        # critical / high / medium / low
    source: str = ""          # 来源：manual / auto / s5 / s6 / s7 / s8 / s9


class KnowledgeStore:
    """
    S10.5 知识库管理器
    持久化测试经验知识，支持标签检索、全文搜索、引用关系
    """

    def __init__(self, store_dir: str = ""):
        self.store_dir = Path(store_dir) if store_dir else Path("knowledge_store")
        self.entries: dict[str, KnowledgeEntry] = {}
        self.tag_index: dict[str, list] = {}       # tag → [entry_id]
        self.category_index: dict[str, list] = {}   # category → [entry_id]
        self._content_index: dict[str, list] = {}   # 分词索引

    def add_entry(self, entry: KnowledgeEntry) -> str:
        """添加知识条目"""
        if not entry.created_at:
            entry.created_at = time.strftime("%Y-%m-%d %H:%M")
        entry.updated_at = time.strftime("%Y-%m-%d %H:%M")

        self.entries[entry.entry_id] = entry

        for tag in entry.tags:
            if tag not in self.tag_index:
                self.tag_index[tag] = []
            if entry.entry_id not in self.tag_index[tag]:
                self.tag_index[tag].append(entry.entry_id)

        if entry.category:
            if entry.category not in self.category_index:
                self.category_index[entry.category] = []
            if entry.entry_id not in self.category_index[entry.category]:
                self.category_index[entry.category].append(entry.entry_id)

        self._update_content_index(entry)
        return entry.entry_id

    def update_entry(self, entry_id: str, updates: dict) -> bool:
        """更新知识条目"""
        if entry_id not in self.entries:
            return False
        entry = self.entries[entry_id]
        self._remove_from_index(entry)
        for key, value in updates.items():
            if hasattr(entry, key):
                setattr(entry, key, value)
        entry.updated_at = time.strftime("%Y-%m-%d %H:%M")
        self._add_to_index(entry)
        return True

    def delete_entry(self, entry_id: str) -> bool:
        """删除知识条目"""
        if entry_id not in self.entries:
            return False
        entry = self.entries[entry_id]
        self._remove_from_index(entry)
        del self.entries[entry_id]
        for other_entry in self.entries.values():
            if entry_id in other_entry.references:
                other_entry.references.remove(entry_id)
        return True

    def get_entry(self, entry_id: str) -> Optional[KnowledgeEntry]:
        """获取单个条目"""
        return self.entries.get(entry_id)

    # ────────── 搜索 ──────────

    def search_by_tag(self, tag: str) -> list[KnowledgeEntry]:
        """按标签搜索"""
        entry_ids = self.tag_index.get(tag, [])
        return [self.entries[eid] for eid in entry_ids if eid in self.entries]

    def search_by_category(self, category: str) -> list[KnowledgeEntry]:
        """按类别搜索"""
        entry_ids = self.category_index.get(category, [])
        return [self.entries[eid] for eid in entry_ids if eid in self.entries]

    def search_by_keyword(self, keyword: str) -> list[KnowledgeEntry]:
        """按关键词搜索"""
        results = []
        keyword_lower = keyword.lower()
        for entry in self.entries.values():
            if (keyword_lower in entry.title.lower() or
                keyword_lower in entry.content.lower()):
                results.append(entry)
        return results

    def search_by_severity(self, severity: str) -> list[KnowledgeEntry]:
        """按严重程度搜索"""
        return [e for e in self.entries.values() if e.severity == severity]

    def search_by_source(self, source: str) -> list[KnowledgeEntry]:
        """按来源搜索"""
        return [e for e in self.entries.values() if e.source == source]

    def search_fulltext(self, query: str) -> list[tuple[KnowledgeEntry, float]]:
        """全文搜索（带相关度评分）"""
        query_terms = query.lower().split()
        if not query_terms:
            return []
        results = []
        for entry in self.entries.values():
            score = 0.0
            text = (entry.title + " " + entry.content).lower()
            for term in query_terms:
                title_lower = entry.title.lower()
                if term in title_lower:
                    score += 3.0
                if term in text:
                    score += 1.0
                if term in [t.lower() for t in entry.tags]:
                    score += 2.0
            if score > 0:
                results.append((entry, score))
        results.sort(key=lambda x: x[1], reverse=True)
        return results

    def search_combined(self, tags: list = None, category: str = "",
                        keyword: str = "", severity: str = "") -> list[KnowledgeEntry]:
        """组合搜索"""
        results = set(self.entries.keys())
        if tags:
            tag_results = set()
            for tag in tags:
                tag_results.update(self.tag_index.get(tag, []))
            results &= tag_results
        if category:
            cat_results = set(self.category_index.get(category, []))
            results &= cat_results
        if keyword:
            kw_results = set()
            keyword_lower = keyword.lower()
            for eid, entry in self.entries.items():
                if (keyword_lower in entry.title.lower() or
                    keyword_lower in entry.content.lower()):
                    kw_results.add(eid)
            results &= kw_results
        if severity:
            sev_results = {eid for eid, e in self.entries.items() if e.severity == severity}
            results &= sev_results
        return [self.entries[eid] for eid in results if eid in self.entries]

    # ────────── 引用关系 ──────────

    def get_references(self, entry_id: str) -> list[KnowledgeEntry]:
        """获取条目引用的其他条目"""
        entry = self.entries.get(entry_id)
        if not entry:
            return []
        return [self.entries[ref_id] for ref_id in entry.references if ref_id in self.entries]

    def get_referenced_by(self, entry_id: str) -> list[KnowledgeEntry]:
        """获取引用了此条目的其他条目"""
        results = []
        for other_entry in self.entries.values():
            if entry_id in other_entry.references:
                results.append(other_entry)
        return results

    def add_reference(self, from_id: str, to_id: str) -> bool:
        """添加引用关系"""
        if from_id not in self.entries or to_id not in self.entries:
            return False
        if to_id not in self.entries[from_id].references:
            self.entries[from_id].references.append(to_id)
        return True

    # ────────── 统计 ──────────

    def get_statistics(self) -> dict:
        """获取知识库统计"""
        by_category = {}
        by_severity = {}
        by_source = {}
        all_tags = {}

        for entry in self.entries.values():
            by_category[entry.category] = by_category.get(entry.category, 0) + 1
            by_severity[entry.severity] = by_severity.get(entry.severity, 0) + 1
            by_source[entry.source] = by_source.get(entry.source, 0) + 1
            for tag in entry.tags:
                all_tags[tag] = all_tags.get(tag, 0) + 1

        return {
            "total_entries": len(self.entries),
            "total_tags": len(self.tag_index),
            "by_category": by_category,
            "by_severity": by_severity,
            "by_source": by_source,
            "top_tags": sorted(all_tags.items(), key=lambda x: x[1], reverse=True)[:10],
            "total_references": sum(len(e.references) for e in self.entries.values()),
        }

    # ────────── 持久化 ──────────

    def save(self) -> None:
        """持久化知识库"""
        self.store_dir.mkdir(parents=True, exist_ok=True)

        entries_data = {}
        for eid, entry in self.entries.items():
            entries_data[eid] = {
                "entry_id": entry.entry_id,
                "title": entry.title,
                "content": entry.content,
                "tags": entry.tags,
                "category": entry.category,
                "project": entry.project,
                "created_at": entry.created_at,
                "updated_at": entry.updated_at,
                "references": entry.references,
                "severity": entry.severity,
                "source": entry.source,
            }

        with open(self.store_dir / "entries.json", "w", encoding="utf-8") as f:
            json.dump(entries_data, f, ensure_ascii=False, indent=2)
        with open(self.store_dir / "tag_index.json", "w", encoding="utf-8") as f:
            json.dump(self.tag_index, f, ensure_ascii=False, indent=2)
        with open(self.store_dir / "category_index.json", "w", encoding="utf-8") as f:
            json.dump(self.category_index, f, ensure_ascii=False, indent=2)

    def load(self) -> None:
        """加载知识库"""
        entries_path = self.store_dir / "entries.json"
        if entries_path.exists():
            with open(entries_path, "r", encoding="utf-8") as f:
                entries_data = json.load(f)
            for eid, data in entries_data.items():
                self.entries[eid] = KnowledgeEntry(**data)

        tag_path = self.store_dir / "tag_index.json"
        if tag_path.exists():
            with open(tag_path, "r", encoding="utf-8") as f:
                self.tag_index = json.load(f)

        cat_path = self.store_dir / "category_index.json"
        if cat_path.exists():
            with open(cat_path, "r", encoding="utf-8") as f:
                self.category_index = json.load(f)

    # ────────── 内部方法 ──────────

    def _update_content_index(self, entry: KnowledgeEntry):
        """更新内容分词索引"""
        text = (entry.title + " " + entry.content).lower()
        terms = re.findall(r'[a-z\u4e00-\u9fff]+', text)
        for term in set(terms):
            if term not in self._content_index:
                self._content_index[term] = []
            if entry.entry_id not in self._content_index[term]:
                self._content_index[term].append(entry.entry_id)

    def _add_to_index(self, entry: KnowledgeEntry):
        """将条目加入索引"""
        for tag in entry.tags:
            if tag not in self.tag_index:
                self.tag_index[tag] = []
            if entry.entry_id not in self.tag_index[tag]:
                self.tag_index[tag].append(entry.entry_id)
        if entry.category:
            if entry.category not in self.category_index:
                self.category_index[entry.category] = []
            if entry.entry_id not in self.category_index[entry.category]:
                self.category_index[entry.category].append(entry.entry_id)
        self._update_content_index(entry)

    def _remove_from_index(self, entry: KnowledgeEntry):
        """从索引中移除条目"""
        for tag in entry.tags:
            if tag in self.tag_index and entry.entry_id in self.tag_index[tag]:
                self.tag_index[tag].remove(entry.entry_id)
        if entry.category in self.category_index and entry.entry_id in self.category_index[entry.category]:
            self.category_index[entry.category].remove(entry.entry_id)
