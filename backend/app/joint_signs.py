"""区段联签台账：记录剖面借用物探解释区段的交接、审核确认与正式用证回执。

这份台账是跨模块记录，不占用 18 个业务模块的名额：
- `profile_section` 是借用方（剖面成果）；
- `seismic_survey` 是出借方（物探解释材料）；
- 每一条联签记录只对应一次「剖面 + 测线 + 材料编号 + 里程区段」的交接。
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from app.seed import PROJ_A

# 联签的完整生命周期：
#   待交接 → 已交接 → 审核中 → 待回执 → 已联签
#                        ↘ 撤回申请中 → 已撤回
JOINT_SIGN_STATUSES = [
    "待交接",
    "已交接",
    "审核中",
    "待回执",
    "已联签",
    "撤回申请中",
    "已撤回",
]

# 仍在接受确认 / 已经是正式签发依据的状态。
ACTIVE_STATUSES = {"审核中", "待回执", "已联签"}

SEED_JOINT_SIGNS: list[dict[str, Any]] = [
    {
        "id": 1,
        "status": "已交接",
        "pending": True,
        "abnormal": False,
        "联签编号": "LJ-WT-L01-01",
        "剖面编号": "PM-A-N2",
        "所属项目": PROJ_A,
        "测线编号": "WT-L01",
        "材料编号": "WT-L01-C1",
        "起始里程(m)": "20",
        "终止里程(m)": "40",
        "交接人": "陈物探",
        "接收人": "李制图",
        "轮次": "第1轮",
        "交接时间": "2026-09-18T09:00:00",
        "正式用证编号": "",
        "用证里程(m)": "",
        "用证材料编号": "",
        "关联审核": "",
        "归还状态": "未归还",
        "归还里程(m)": "",
        "回执状态": "未回执",
        "回执次数": 0,
        "归还次数": 0,
        "最近回执时间": "",
        "审核通过时间": "",
        "备注说明": "WT-L01 第一批处理解释 20-40m，已交 PM-A-N2 剖面用证",
    },
    {
        "id": 2,
        "status": "已交接",
        "pending": True,
        "abnormal": False,
        "联签编号": "LJ-WT-L01-02",
        "剖面编号": "PM-A-S",
        "所属项目": PROJ_A,
        "测线编号": "WT-L01",
        "材料编号": "WT-L01-C2",
        "起始里程(m)": "40",
        "终止里程(m)": "60",
        "交接人": "陈物探",
        "接收人": "李制图",
        "轮次": "第1轮",
        "正式用证编号": "",
        "用证里程(m)": "",
        "用证材料编号": "",
        "关联审核": "",
        "归还状态": "未归还",
        "归还里程(m)": "",
        "回执状态": "未回执",
        "回执次数": 0,
        "归还次数": 0,
        "最近回执时间": "",
        "审核通过时间": "",
        "备注说明": "WT-L01 第二批处理解释 40-60m，已交 PM-A-S 剖面",
    },
]


class JointSignStore:
    """独立于 18 个业务模块的联签台账。"""

    def __init__(self) -> None:
        self._rows: list[dict[str, Any]] = deepcopy(SEED_JOINT_SIGNS)

    def rows(self) -> list[dict[str, Any]]:
        return self._rows

    def find(self, entry_id: int) -> dict[str, Any] | None:
        for row in self._rows:
            if int(row.get("id", 0)) == entry_id:
                return row
        return None

    def find_by_no(self, sign_no: str) -> dict[str, Any] | None:
        for row in self._rows:
            if row.get("联签编号") == sign_no:
                return row
        return None

    def by_line(self, line: str) -> list[dict[str, Any]]:
        return [row for row in self._rows if row.get("测线编号") == line]

    def by_profile(self, profile_no: str) -> list[dict[str, Any]]:
        return [row for row in self._rows if row.get("剖面编号") == profile_no]

    def next_id(self) -> int:
        return max((int(row.get("id", 0)) for row in self._rows), default=0) + 1

    def add(self, row: dict[str, Any]) -> dict[str, Any]:
        row = dict(row)
        row["id"] = self.next_id()
        self._rows.append(row)
        return row


joint_store = JointSignStore()


def normalize_mileage(value: Any) -> str:
    """把 20、20.0、20～40、20-40 等写法统一成 `20-40`。"""
    text = str(value or "").strip().replace("～", "-").replace("~", "-").replace("—", "-")
    text = text.replace(" ", "")
    return text


def interval_text(sign: dict[str, Any]) -> str:
    return normalize_mileage(f"{sign.get('起始里程(m)', '')}-{sign.get('终止里程(m)', '')}")


def profile_uses_sign(profile: dict[str, Any] | None, sign: dict[str, Any]) -> bool:
    """剖面是否正在把这条联签当作正式签发依据。"""
    if not profile:
        return False
    if profile.get("status") != "已审核":
        return False
    return str(profile.get("联签编号", "")) == str(sign.get("联签编号", ""))


def sign_in_formal_use(sign: dict[str, Any]) -> dict[str, Any] | None:
    """返回仍在使用该解释的已审核剖面；没有则返回 None。"""
    # 延迟导入避免与业务服务形成环。
    from app.store import store

    for profile in store.rows("profile_section"):
        if profile_uses_sign(profile, sign):
            return profile
    return None


def present_sign(sign: dict[str, Any]) -> dict[str, Any]:
    """详情/动作返回时补充“本轮正在确认哪份材料”等派生字段。"""
    row = dict(sign)
    row["本轮联签编号"] = sign.get("联签编号", "")
    row["本轮轮次"] = sign.get("轮次", "")
    row["本轮材料编号"] = sign.get("材料编号", "")
    row["本轮里程(m)"] = interval_text(sign)
    row["回执是否已办理"] = bool(sign.get("回执次数")) or sign.get("status") == "已联签"
    profile = sign_in_formal_use(sign)
    row["是否正式剖面依据"] = profile is not None
    used_formally = sign.get("status") == "已联签"
    row["是否已用于正式交付"] = used_formally
    # “已归还”指解释退回物探台账且未进入正式交付；已用于正式交付的联签记为
    # “已用于正式交付”，两者互斥，避免同一条解释既显示已返还又继续充当签发依据。
    row["是否已归还"] = sign.get("归还状态") == "已归还" and not used_formally
    if profile is not None:
        row["依据剖面编号"] = profile.get("剖面编号", "")
    else:
        row["依据剖面编号"] = ""
    if sign.get("status") in {"审核中", "待回执", "撤回申请中", "已联签"}:
        row["当前确认材料编号"] = sign.get("材料编号", "")
        row["当前确认里程(m)"] = interval_text(sign)
    else:
        row["当前确认材料编号"] = ""
        row["当前确认里程(m)"] = ""
    return row
