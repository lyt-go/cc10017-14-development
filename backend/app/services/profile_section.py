"""剖面图编绘领域服务

剖面审核通过时会记录本轮采用的区段联签：
- 若剖面登记了 `联签编号`，审核只接受该联签当前轮次的材料；
- 旧剖面（未登记联签）仍按原逻辑审核，原比例尺、端点等字段保持可查。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.services.joint_sign import REVIEW_ACTIONS, profile_joint_info, request_review
from app.store import store


def _now() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


class ProfileSectionService(BaseModuleService):
    MODULE = "profile_section"
    ENTITY = "剖面资料"
    LIST_FIELDS = ["剖面编号", "所属项目", "剖面起点", "剖面终点", "水平比例尺", "垂直比例尺", "编绘人", "联签编号", "备注说明"]
    REQUIRED_FIELDS = ["剖面编号", "所属项目", "剖面起点"]
    STATUS_ORDER = ["待编绘", "编绘中", "已提交", "已审核"]
    ACTION_RULES = {"开始编绘": "编绘中", "提交剖面": "已提交", "审核通过": "已审核"}
    NEGATIVE_ACTIONS = []

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        profile = store.find(self.MODULE, entry_id)
        if profile is None:
            return None
        entry = dict(profile)
        # 原比例尺、端点始终原样保留，未联签的历史剖面直接调看即可。
        entry["比例尺"] = {
            "水平比例尺": profile.get("水平比例尺", ""),
            "垂直比例尺": profile.get("垂直比例尺", ""),
        }
        entry["端点"] = {
            "剖面起点": profile.get("剖面起点", ""),
            "剖面终点": profile.get("剖面终点", ""),
        }
        entry["联签"] = profile_joint_info(profile)
        return entry

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super().create_entry(values)
        if missing or entry is None:
            return entry, missing
        # 联签编号属于剖面与物探的关联键，不在列表字段里，单独补存。
        sign_no = str(values.get("联签编号") or "").strip()
        if sign_no:
            entry["联签编号"] = sign_no
        return entry, []

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        profile = store.find(self.MODULE, entry_id)
        if profile is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action == "审核通过":
            return self._approve(profile)
        entry, message = super().run_action(entry_id, action)
        return entry, message

    def run_action_with_values(
        self, entry_id: int, action: str, values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        profile = store.find(self.MODULE, entry_id)
        if profile is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        # 制图员可以直接从剖面端为关联的联签发出审核请求，与本轮材料一一对应。
        if action in REVIEW_ACTIONS:
            from app.joint_signs import joint_store

            sign_no = str(values.get("联签编号") or profile.get("联签编号") or "").strip()
            sign = joint_store.find_by_no(sign_no) if sign_no else None
            if sign is None:
                return None, f"剖面 {profile.get('剖面编号')} 没有关联可发出审核的区段联签"
            if str(sign.get("剖面编号", "")) != str(profile.get("剖面编号", "")):
                return None, (
                    f"联签 {sign_no} 登记给剖面 {sign.get('剖面编号')}，"
                    f"与当前剖面 {profile.get('剖面编号')} 不一致"
                )
            if profile.get("status") not in {"已提交", "已审核"}:
                return None, f"剖面 {profile.get('剖面编号')} 尚未提交，不能发出审核请求"
            entry, message = request_review(sign, values)
            if entry is None:
                return None, message
            entry["剖面编号"] = profile.get("剖面编号", "")
            entry["当前确认材料编号"] = sign.get("材料编号", "")
            return entry, message
        return self.run_action(entry_id, action)

    def _approve(self, profile: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        from app.joint_signs import interval_text, joint_store, present_sign, sign_in_formal_use

        sign_no = str(profile.get("联签编号", "")).strip()
        if not sign_no:
            # 未做联签的旧剖面：保持原有审核行为，比例尺和端点不变。
            entry, message = super().run_action(int(profile.get("id", 0)), "审核通过")
            if entry is not None:
                entry["联签"] = None
            return entry, message

        sign = joint_store.find_by_no(sign_no)
        if sign is None:
            return None, f"剖面 {profile.get('剖面编号')} 关联的联签 {sign_no} 不存在"
        if sign.get("status") == "撤回申请中":
            return None, (
                f"联签 {sign_no} 的 {interval_text(sign)} 已申请撤回，"
                "本轮材料不能再作为正式剖面签发依据，请等待物探确认或改用更正资料"
            )
        if sign.get("status") == "已撤回":
            return None, (
                f"联签 {sign_no} 的 {interval_text(sign)} 已撤回，"
                "本轮材料不能再作为正式剖面签发依据"
            )
        if sign.get("status") != "审核中":
            return None, (
                f"联签 {sign_no} 当前状态为「{sign.get('status')}」，"
                "请先在物探端交接区段并发出审核请求"
            )
        if str(sign.get("剖面编号", "")) != str(profile.get("剖面编号", "")):
            return None, (
                f"联签 {sign_no} 登记给剖面 {sign.get('剖面编号')}，"
                f"与当前剖面 {profile.get('剖面编号')} 不一致"
            )

        profile["status"] = "已审核"
        profile["pending"] = False
        profile["abnormal"] = False
        profile["联签编号"] = sign_no
        profile["联签状态"] = "待回执"
        # 记录本次审核依据的材料编号与里程，供物探端回执核对。
        profile["审核材料编号"] = sign.get("材料编号", "")
        profile["审核里程(m)"] = interval_text(sign)
        profile["审核通过时间"] = _now()
        profile["关联审核"] = f"审核-{profile.get('剖面编号')}-{sign.get('轮次', '')}"
        sign["status"] = "待回执"
        sign["pending"] = True
        sign["关联审核"] = profile["关联审核"]
        sign["关联审核剖面"] = profile.get("剖面编号", "")
        sign["审核通过时间"] = profile["审核通过时间"]
        sign["依据剖面编号"] = profile.get("剖面编号", "")
        entry = dict(profile)
        entry["比例尺"] = {
            "水平比例尺": profile.get("水平比例尺", ""),
            "垂直比例尺": profile.get("垂直比例尺", ""),
        }
        entry["端点"] = {
            "剖面起点": profile.get("剖面起点", ""),
            "剖面终点": profile.get("剖面终点", ""),
        }
        entry["联签"] = profile_joint_info(profile)
        other = sign_in_formal_use(sign)
        if other is not None:
            entry["正式依据剖面"] = other.get("剖面编号", "")
        return entry, (
            f"剖面 {profile.get('剖面编号')} 已审核通过：关联联签 {sign_no}，"
            f"本轮材料 {present_sign(sign).get('材料编号')}，里程 {interval_text(sign)}"
        )
