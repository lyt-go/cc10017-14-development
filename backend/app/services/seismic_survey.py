"""物探测试领域服务

物探端在原有上传/处理/标记异常之外，增加了与剖面的区段联签操作：
- 处理数据：核对剖面关联与可撤回里程，登记更正材料的可采用区段；
- 撤回解释：对尚未进入正式签发的本轮材料发起撤回；
- 联签回执：剖面签发后由物探确认正式用证，重试只回查同一轮。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.joint_sign import (
    HANDOVER_ACTIONS,
    RECEIPT_ACTIONS,
    WITHDRAW_ACTIONS,
    handover,
    line_availability,
    process_seismic,
    receipt,
    receipt_view,
    withdraw_seismic,
)
from app.joint_signs import joint_store
from app.store import store


class SeismicSurveyService(BaseModuleService):
    MODULE = "seismic_survey"
    ENTITY = "物探数据"
    LIST_FIELDS = ["测线编号", "测试方法", "测线长度(m)", "采集参数", "原始数据", "处理人", "测试日期", "备注说明"]
    REQUIRED_FIELDS = ["测线编号", "测试方法", "测线长度(m)"]
    STATUS_ORDER = ["待采集", "已采集", "已处理", "异常测线"]
    ACTION_RULES = {"上传数据": "已采集", "处理数据": "已处理", "标记异常": "异常测线"}
    NEGATIVE_ACTIONS = []

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        survey = store.find(self.MODULE, entry_id)
        if survey is None:
            return None
        entry = dict(survey)
        availability = line_availability(str(survey.get("测线编号", "")))
        entry["区段情况"] = availability
        entry["可采用区段"] = availability["可采用区段"]
        entry["可撤回里程(m)"] = availability["可撤回里程(m)"]
        entry["仍在正式剖面中使用的区段"] = availability["仍在正式剖面中使用的区段"]
        entry["正式用证里程"] = availability["正式用证里程"]
        entry["联签记录"] = availability["联签记录"]
        return entry

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry, message = super().run_action(entry_id, action)
        if entry is None:
            return entry, message
        # 原有动作完成后回带该测线的联签情况，便于处理后立即核对。
        entry["区段情况"] = line_availability(str(entry.get("测线编号", "")))
        return entry, message

    def run_action_with_values(
        self, entry_id: int, action: str, values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        if action in WITHDRAW_ACTIONS:
            return withdraw_seismic(entry_id, values)
        if action in RECEIPT_ACTIONS:
            return self._receipt(entry_id, values)
        if action in HANDOVER_ACTIONS:
            return self._handover(entry_id, values)
        if action == "处理数据":
            return process_seismic(entry_id, values)
        return self.run_action(entry_id, action)

    def _handover(
        self, entry_id: int, values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        sign = None
        if values.get("联签记录id"):
            sign = joint_store.find(int(values["联签记录id"]))
        elif values.get("联签编号"):
            sign = joint_store.find_by_no(str(values["联签编号"]))
        if sign is None:
            return None, "请指定要交接的区段联签记录（联签记录id 或 联签编号）"
        return handover(sign, values)

    def _receipt(
        self, entry_id: int, values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        """按联签记录 id 办理正式用证回执；同一条线可有多份材料。"""
        sign = None
        if values.get("联签记录id"):
            sign = joint_store.find(int(values["联签记录id"]))
        elif values.get("联签编号"):
            sign = joint_store.find_by_no(str(values["联签编号"]))
        else:
            survey = store.find("seismic_survey", entry_id)
            line = str((survey or {}).get("测线编号", ""))
            sign = next((row for row in joint_store.by_line(line)
                         if row.get("status") == "待回执"), None)
        if sign is None:
            return None, "没有找到待回执的区段联签记录"
        entry, message = receipt(sign, values)
        if entry is not None:
            survey = store.find("seismic_survey", entry_id)
            line = str((survey or {}).get("测线编号", ""))
            entry["测线编号"] = line
            entry["回执查询"] = receipt_view(int(sign.get("id", 0)))
            entry["区段情况"] = line_availability(line)
        return entry, message
