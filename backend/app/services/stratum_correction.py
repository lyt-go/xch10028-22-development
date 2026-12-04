"""层位订正交接 -- 遗物与发掘日志共用的层位订正交接单。

归属一致性订正：遗物归属层位更正后，凭交接单把同一件实物的旧标（日志记载）
与新标（遗物登记）沿本次订正关联起来；邻方同号器物不随本单关联，须单独办理。
发掘日志的审阅接口读取本单办理审阅交班：先承认旧日志的现场见证，
物证随交班在新层位生效，图纸标签等待核材料仍由接班人核对。
"""
from __future__ import annotations

import re
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

# 遗物登记里视为“已确认出土”的状态，用于层位现账计件
CONFIRMED_STATUSES = ("已登记", "已清洗", "已入库")
# 交接单已交班（含办结）的状态
HANDED_STATUSES = ("已交班", "已办结")


class StratumCorrectionService(BaseModuleService):
    MODULE = "stratum_correction"
    ENTITY = "交接单"
    LIST_FIELDS = ["交接单号", "遗物编号", "出土地点", "原层位", "新层位", "关联日志号",
                   "签收见证人", "待核材料", "交班人", "接班人", "备注说明"]
    REQUIRED_FIELDS = ["交接单号", "遗物编号", "出土地点", "原层位", "新层位", "关联日志号"]
    STATUS_ORDER = ["待交接", "交接中", "已交班", "已办结"]
    ACTION_RULES = {"受理订正": "交接中", "办结归档": "已办结"}
    NEGATIVE_ACTIONS = []
    LINK_FIELD = "遗物编号"
    LINK_TARGET = "artifact_register"
    LINK_TARGET_FIELD = "遗物编号"

    # ---- 登记（含续接） ----

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        # 网络恢复后凭原日志号续接：同一份订正（日志号+遗物+地点+原新层位）
        # 已存在时返回原单，不另开新单，也不产生另一份已交班的发现
        existing = self.find_matching(values)
        if existing is not None:
            return existing, []
        if self.find_by_no(str(values.get("交接单号", "")).strip()) is not None:
            return None, [f"交接单号{values.get('交接单号')}已存在"]
        problems = self._validate_consistency(values)
        if problems:
            return None, problems
        return super()._create_entry(values)

    # ---- 查询 ----

    @staticmethod
    def _identity(row: dict[str, Any]) -> tuple[str, ...]:
        return tuple(str(row.get(f, "")).strip() for f in
                     ("关联日志号", "遗物编号", "出土地点", "原层位", "新层位"))

    def find_matching(self, values: dict[str, Any]) -> dict[str, Any] | None:
        """按订正身份（日志号+遗物+地点+原新层位）查已有交接单。"""
        wanted = self._identity(values)
        return next((r for r in store.rows(self.MODULE)
                     if self._identity(r) == wanted), None)

    def find_by_no(self, form_no: str) -> dict[str, Any] | None:
        return next((r for r in store.rows(self.MODULE)
                     if str(r.get("交接单号", "")) == form_no), None)

    def find_by_log(self, log_no: str, art_code: str | None = None) -> dict[str, Any] | None:
        """按关联日志号（可再加遗物编号）查交接单。"""
        for row in store.rows(self.MODULE):
            if str(row.get("关联日志号", "")) != log_no:
                continue
            if art_code and str(row.get("遗物编号", "")) != art_code:
                continue
            return row
        return None

    def same_object(self, form: dict[str, Any]) -> dict[str, Any] | None:
        """按遗物编号+出土地点锁定同一件实物；邻方同号器物不算。"""
        matches = [a for a in store.rows("artifact_register")
                   if str(a.get("遗物编号", "")) == str(form.get("遗物编号", ""))
                   and str(a.get("出土地点", "")) == str(form.get("出土地点", ""))]
        return matches[0] if len(matches) == 1 else None

    @staticmethod
    def witnesses_of(form: dict[str, Any]) -> list[str]:
        raw = str(form.get("签收见证人", ""))
        return [w for w in re.split(r"[、,，/；;\s]+", raw) if w]

    @staticmethod
    def layer_ledger(*layer_codes: str) -> dict[str, Any]:
        """层位现账：各层已确认出土件数（已登记/已清洗/已入库）与待确认件数。"""
        artifacts = store.rows("artifact_register")
        ledger: dict[str, Any] = {}
        for code in layer_codes:
            if not code:
                continue
            in_layer = [a for a in artifacts if str(a.get("出土层位", "")) == code]
            confirmed = [a for a in in_layer if a.get("status") in CONFIRMED_STATUSES]
            ledger[code] = {
                "已确认件数": len(confirmed),
                "确认遗物": [str(a.get("遗物编号", "")) for a in confirmed],
                "待确认件数": len(in_layer) - len(confirmed),
            }
        return ledger

    # ---- 一致性校验 ----

    def _validate_consistency(self, form: dict[str, Any]) -> list[str]:
        """归属一致性：旧标新标只能沿同一件实物关联，且实物归属已更正为新层位。"""
        problems: list[str] = []
        old_layer = str(form.get("原层位", "")).strip()
        new_layer = str(form.get("新层位", "")).strip()
        if old_layer == new_layer:
            problems.append("原层位与新层位相同，无需订正")
        strata = {str(s.get("层位编号", "")) for s in store.rows("stratum_record")}
        if old_layer and old_layer not in strata:
            problems.append(f"原层位{old_layer}未在地层记录中登记")
        if new_layer and new_layer not in strata:
            problems.append(f"新层位{new_layer}未在地层记录中登记")
        artifact = self.same_object(form)
        if artifact is None:
            problems.append(
                f"{form.get('遗物编号')}在{form.get('出土地点')}找不到同一实物，"
                "邻方同号器物须单独办理，不能沿本次订正关联"
            )
        elif str(artifact.get("出土层位", "")) != new_layer:
            problems.append(
                f"{form.get('遗物编号')}现登记层位为{artifact.get('出土层位')}，"
                f"尚未更正为{new_layer}，归属不一致不能关联"
            )
        journal = self._journal_for(str(form.get("关联日志号", "")).strip())
        if journal is None:
            problems.append(f"关联日志{form.get('关联日志号')}不存在")
        else:
            text = "".join(str(journal.get(f, "")) for f in ("工作内容", "重要发现", "备注说明"))
            if str(form.get("遗物编号", "")) not in text:
                problems.append("关联日志未记载该遗物旧标，不能沿本次订正关联")
        return problems

    @staticmethod
    def _journal_for(log_no: str) -> dict[str, Any] | None:
        return next((r for r in store.rows("daily_journal")
                     if str(r.get("日志编号", "")).strip() == log_no), None)

    # ---- 审阅交班（由发掘日志的审阅接口调用） ----

    def review_handover(self, journal: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        """发掘日志审阅通过时读取本单办理交班。

        承认旧日志两名现场人员的实物签收见证，原班物证随本次交班在新层位归属下
        生效；图纸标签等待核材料仍挂接班人。重复审阅凭原日志号续接，不重复交班。
        """
        log_no = str(journal.get("日志编号", "")).strip()
        form = self.find_by_log(log_no)
        if form is None:
            return None, f"日志{log_no}没有关联的层位订正交接单"
        if form.get("status") in HANDED_STATUSES and journal.get("status") == "已审阅":
            return journal, (
                f"凭原日志号{log_no}续接：交接单{form.get('交接单号')}当前为{form.get('status')}，"
                "未产生另一份已交班的发现"
            )
        problems = self._validate_consistency(form)
        if problems:
            return None, "；".join(problems)
        witnesses = self.witnesses_of(form)
        if len(witnesses) < 2:
            return None, "实物签收见证人不足两名，暂不能承认现场见证"
        rows = store.rows(self.MODULE)
        target = next(r for r in rows if r["id"] == form["id"])
        target["status"] = "已交班"
        target["pending"] = True  # 图纸标签对应关系仍待接班人核对
        store.save_rows(self.MODULE, rows)
        journal["status"] = "已审阅"
        journal["pending"] = True
        journal["abnormal"] = False
        journal["交班记录"] = {
            "交接单号": form.get("交接单号"),
            "现场见证承认": True,
            "见证人": form.get("签收见证人"),
            "物证生效层位": form.get("新层位"),
            "待核证据": [{"材料": form.get("待核材料"), "核对人": form.get("接班人")}],
        }
        return journal, (
            f"日志档案已审阅交班：承认{form.get('签收见证人')}的现场见证，"
            f"{form.get('遗物编号')}随交接单{form.get('交接单号')}在{form.get('新层位')}归属下生效，"
            f"{form.get('待核材料')}仍由{form.get('接班人')}核对"
        )

    # ---- 交班汇总（重新打开日志时展示） ----

    def handover_summary(self, form: dict[str, Any]) -> dict[str, Any]:
        """本次交班能否承认现场见证、尚待核实的材料归属、相关层位现账件数。"""
        witnesses = self.witnesses_of(form)
        handed = form.get("status") in HANDED_STATUSES
        artifact = self.same_object(form)
        effective = (
            handed
            and artifact is not None
            and artifact.get("status") in CONFIRMED_STATUSES
            and str(artifact.get("出土层位", "")) == str(form.get("新层位", ""))
        )
        pending_items = []
        if form.get("status") != "已办结" and str(form.get("待核材料", "")).strip():
            pending_items.append({"材料": form.get("待核材料"), "核对人": form.get("接班人", "")})
        return {
            "handover": form,
            "现场见证": {
                "能否承认": len(witnesses) >= 2,
                "已承认": handed and len(witnesses) >= 2,
                "见证人": form.get("签收见证人", ""),
                "见证人数": len(witnesses),
            },
            "物证生效": {
                "获准": effective,
                "遗物编号": form.get("遗物编号", ""),
                "生效层位": form.get("新层位", ""),
            },
            "待核证据": pending_items,
            "现账": self.layer_ledger(str(form.get("原层位", "")), str(form.get("新层位", ""))),
        }
