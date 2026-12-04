"""遗物登记 -- 出土遗物的登记与管理。上游依赖地层记录，下游供文物修复和陶器类型学引用。"""
from __future__ import annotations
from typing import Any
from app.services.base import BaseModuleService
from app.store import store


class ArtifactRegisterService(BaseModuleService):
    MODULE = "artifact_register"
    ENTITY = "遗物档案"
    LIST_FIELDS = ["遗物编号", "出土地点", "出土层位", "遗物类型", "器物名称", "完整程度", "登记人", "备注说明"]
    REQUIRED_FIELDS = ["遗物编号", "出土地点", "出土层位"]
    STATUS_ORDER = ["待登记", "已登记", "已清洗", "已入库"]
    ACTION_RULES = {"确认遗物": "已登记", "清洗登记": "已清洗", "入库归档": "已入库"}
    NEGATIVE_ACTIONS = []
    LINK_FIELD = "出土层位"
    LINK_TARGET = "stratum_record"
    LINK_TARGET_FIELD = "层位编号"
    CROSS_CHECK = [
        {"actions": ["确认遗物"], "module": "stratum_record",
         "link_field": "出土层位", "target_field": "层位编号",
         "require_statuses": ["已记录", "已复核"], "require_exists": True},
    ]

    def artifact_lifecycle(self, artifact_id: int) -> dict[str, Any]:
        """遗物全生命周期：出土层位→修复状态→类型鉴定→环境监测。"""
        entry = store.find(self.MODULE, artifact_id)
        if entry is None:
            return {"ok": False, "message": f"遗物 {artifact_id} 不存在"}
        art_code = entry.get("遗物编号", "")
        restorations = [r for r in store.rows("restoration_record")
                        if str(r.get("修复对象", "")) == art_code]
        ceramics = [r for r in store.rows("ceramic_typology")
                    if str(r.get("器物编号", "")) == art_code]
        env_records = []
        for rest in restorations:
            env_records.extend([r for r in store.rows("conservation_env")
                                if str(r.get("保存空间", "")) == rest.get("修复对象", "")])
        photos = [r for r in store.rows("photography_log")
                  if str(r.get("拍摄对象", "")) == art_code]
        # 层位订正交接单：遗物与发掘日志共用；按出土地点限定同一件实物，邻方同号不算
        corrections = [c for c in store.rows("stratum_correction")
                       if str(c.get("遗物编号", "")) == art_code
                       and str(c.get("出土地点", "")) == str(entry.get("出土地点", ""))]
        return {
            "ok": True, "artifact": entry,
            "restorations": [{"id": r["id"], "method": r.get("修复方法"), "status": r.get("status")} for r in restorations],
            "ceramic_analyses": [{"id": c["id"], "type": c.get("器型类型"), "period": c.get("分期断代")} for c in ceramics],
            "environment_records": len(env_records),
            "photos": len(photos),
            "corrections": [{"交接单号": c.get("交接单号"), "原层位": c.get("原层位"),
                             "新层位": c.get("新层位"), "关联日志号": c.get("关联日志号"),
                             "status": c.get("status")} for c in corrections],
        }