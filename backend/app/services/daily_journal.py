"""发掘日志 -- 每日发掘工作日志管理。关联探方，下游供田野报告汇总。

层位订正交接：日志登记日志编号后，网络中断可凭原日志号续接补报，不产生
另一份已交班的发现；审阅通过时读取关联的层位订正交接单办理正式交班，
交班结果（现场见证、物证生效层位、待核证据）回写在日志上，重新打开可查。
"""
from __future__ import annotations
from typing import Any
from app.services.base import BaseModuleService, _get_service
from app.store import store


class DailyJournalService(BaseModuleService):
    MODULE = "daily_journal"
    ENTITY = "日志档案"
    LIST_FIELDS = ["日志编号", "发掘日期", "所属探方", "工作内容", "重要发现", "环境条件", "记录人", "到场人员", "备注说明"]
    REQUIRED_FIELDS = ["发掘日期", "所属探方", "工作内容"]
    STATUS_ORDER = ["待填写", "已填写", "已审阅", "需补充"]
    ACTION_RULES = {"提交日志": "已填写", "审阅通过": "已审阅", "退回补充": "需补充"}
    NEGATIVE_ACTIONS = []
    LINK_FIELD = "所属探方"
    LINK_TARGET = "trench_layout"
    LINK_TARGET_FIELD = "探方编号"
    CROSS_CHECK = [
        {"actions": ["提交日志"], "module": "trench_layout",
         "link_field": "所属探方", "target_field": "探方编号",
         "require_statuses": ["已布设", "发掘中"], "require_exists": True},
    ]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        # 凭原日志号续接：同一日志编号已登记时返回原记录，不重复补报
        log_no = str(values.get("日志编号") or "").strip()
        if log_no:
            existing = next((r for r in store.rows(self.MODULE)
                             if str(r.get("日志编号", "")).strip() == log_no), None)
            if existing is not None:
                return existing, []
        return super()._create_entry(values)

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action == "审阅通过":
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            log_no = str(entry.get("日志编号", "") or "").strip()
            if log_no:
                correction = _get_service("stratum_correction")
                if correction is not None and correction.find_by_log(log_no) is not None:
                    # 审阅接口读取层位订正交接单，办理正式审阅交班
                    return correction.review_handover(entry)
        return super()._run_action(entry_id, action)

    def journal_handover(self, journal_id: int) -> dict[str, Any]:
        """重新打开日志时的交班视图：现场见证是否获准、待核证据、相关层位现账。"""
        entry = store.find(self.MODULE, journal_id)
        if entry is None:
            return {"ok": False, "message": f"日志档案 {journal_id} 不存在或已归档"}
        log_no = str(entry.get("日志编号", "") or "").strip()
        if not log_no:
            return {"ok": True, "journal": entry, "handover": None,
                    "message": "该日志未登记日志编号，不参与层位订正交接"}
        correction = _get_service("stratum_correction")
        form = correction.find_by_log(log_no) if correction is not None else None
        if form is None:
            return {"ok": True, "journal": entry, "日志号": log_no, "handover": None,
                    "message": "该日志没有关联的层位订正交接单"}
        return {"ok": True, "journal": entry, "日志号": log_no,
                **correction.handover_summary(form)}

    def journal_report_export(self, trench_code: str = "") -> dict[str, Any]:
        """导出探索方或全部日志作为报告素材。"""
        rows = store.rows(self.MODULE)
        if trench_code:
            rows = [r for r in rows if str(r.get("所属探方", "")) == trench_code]
        by_date = {}
        for r in rows:
            d = r.get("发掘日期", "")
            if d not in by_date:
                by_date[d] = []
            by_date[d].append({
                "id": r["id"], "trench": r.get("所属探方"),
                "work": r.get("工作内容"), "findings": r.get("重要发现"),
                "staff": r.get("到场人员"), "status": r.get("status"),
            })
        return {
            "ok": True, "total_days": len(by_date),
            "total_entries": len(rows),
            "daily_log": {k: v for k, v in sorted(by_date.items())},
        }
