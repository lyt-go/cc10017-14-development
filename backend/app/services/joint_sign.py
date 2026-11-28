"""区段联签领域逻辑：交接、审核请求、撤回、正式用证回执与可用区段查询。

这里刻意不把联签塞进 18 个业务模块：联签是剖面（借用方）与物探（出借方）
之间的一次跨模块交接记录，单独维护才能保证「一次联签只对应一份材料的一个
里程区段」。剖面服务和物探服务在动作里调用本模块，路由层只做转发。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.joint_signs import (
    interval_text,
    joint_store,
    present_sign,
    profile_uses_sign,
    sign_in_formal_use,
)
from app.store import store

# 联签动作别名，兼容前端和接口调用时的不同措辞。
HANDOVER_ACTIONS = {"交接区段", "交接", "登记交接", "交付解释"}
REVIEW_ACTIONS = {"发出审核请求", "提交审核", "申请审核", "请求审核"}
WITHDRAW_ACTIONS = {"撤回申请", "申请撤回", "申请撤回解释", "撤回解释"}
CONFIRM_WITHDRAW_ACTIONS = {"确认撤回", "同意撤回", "撤回通过"}
RECEIPT_ACTIONS = {"联签回执", "回执", "正式用证回执", "确认交付"}
RETURN_ACTIONS = {"归还区段", "归还", "确认归还"}


def _now() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return default


def _reject(message: str) -> tuple[None, str]:
    return None, message


def _seismic(seismic_id: int) -> dict[str, Any] | None:
    return store.find("seismic_survey", seismic_id)


def _profile(profile_no: str) -> dict[str, Any] | None:
    for profile in store.rows("profile_section"):
        if profile.get("剖面编号") == profile_no:
            return profile
    return None


def _line(value: dict[str, Any] | None) -> str:
    value = value or {}
    return str(value.get("测线编号") or value.get("line") or value.get("line_no") or "").strip()


def _sign_key(sign: dict[str, Any]) -> str:
    return str(sign.get("联签编号", ""))


def list_signs(
    *,
    filters: dict[str, str] | None = None,
    keyword: str | None = None,
    status: str | None = None,
    page: int = 1,
    size: int = 20,
) -> tuple[list[dict[str, Any]], int]:
    rows = list(joint_store.rows())
    fields = ["联签编号", "剖面编号", "测线编号", "材料编号", "所属项目", "状态"]
    for field, expected in (filters or {}).items():
        if field in fields:
            rows = [
                row for row in rows
                if expected.casefold() in str(row.get(field, "")).casefold()
            ]
    if keyword:
        rows = [
            row for row in rows
            if any(keyword.casefold() in str(row.get(field, "")).casefold()
                   for field in ("联签编号", "剖面编号", "测线编号", "材料编号"))
        ]
    if status:
        rows = [row for row in rows if row.get("status") == status]
    total = len(rows)
    start = (page - 1) * size
    return [present_sign(row) for row in rows[start:start + size]], total


def get_sign(entry_id: int) -> dict[str, Any] | None:
    sign = joint_store.find(entry_id)
    return present_sign(sign) if sign else None

def get_sign_by_no(sign_no: str) -> dict[str, Any] | None:
    sign = joint_store.find_by_no(sign_no)
    return present_sign(sign) if sign else None


def create_sign(values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
    required = ["测线编号", "材料编号", "起始里程(m)", "终止里程(m)"]
    missing = [field for field in required if not str(values.get(field) or "").strip()]
    if missing:
        return None, missing
    line = _line(values)
    material = str(values.get("材料编号", "")).strip()
    if any(row.get("测线编号") == line and row.get("材料编号") == material
           for row in joint_store.rows()):
        return None, [f"材料编号 {material} 已在测线 {line} 登记过联签"]
    start = _as_int(values.get("起始里程(m)"), -1)
    end = _as_int(values.get("终止里程(m)"), -1)
    if start < 0 or end <= start:
        return None, ["里程区段不合法，终止里程必须大于起始里程"]
    sign_no = str(values.get("联签编号") or "").strip()
    if not sign_no:
        sign_no = f"LJ-{line}-{len(joint_store.by_line(line)) + 1:02d}"
    if joint_store.find_by_no(sign_no):
        return None, [f"联签编号 {sign_no} 已存在"]
    row = {
        "status": "待交接",
        "pending": True,
        "abnormal": False,
        "联签编号": sign_no,
        "剖面编号": str(values.get("剖面编号", "")).strip(),
        "所属项目": str(values.get("所属项目", "")).strip(),
        "测线编号": line,
        "材料编号": material,
        "起始里程(m)": str(start),
        "终止里程(m)": str(end),
        "交接人": str(values.get("交接人", "")).strip(),
        "接收人": str(values.get("接收人", "")).strip(),
        "轮次": str(values.get("轮次", "第1轮")).strip() or "第1轮",
        "材料类型": str(values.get("材料类型", "处理解释")).strip() or "处理解释",
        "正式用证编号": "",
        "用证里程(m)": "",
        "用证材料编号": "",
        "关联审核": "",
        "关联审核剖面": "",
        "归还状态": "未归还",
        "归还里程(m)": "",
        "回执状态": "未回执",
        "回执次数": 0,
        "归还次数": 0,
        "最近回执时间": "",
        "审核通过时间": "",
        "备注说明": str(values.get("备注说明", "")).strip(),
    }
    created = joint_store.add(row)
    return present_sign(created), []


def run_action(
    entry_id: int,
    action: str,
    values: dict[str, Any] | None = None,
) -> tuple[dict[str, Any] | None, str]:
    sign = joint_store.find(entry_id)
    if sign is None:
        return None, f"区段联签记录 {entry_id} 不存在"
    values = values or {}
    if action in HANDOVER_ACTIONS:
        return handover(sign, values)
    if action in REVIEW_ACTIONS:
        return request_review(sign, values)
    if action in WITHDRAW_ACTIONS:
        return withdraw_request(sign, values)
    if action in CONFIRM_WITHDRAW_ACTIONS:
        return confirm_withdraw(sign, values)
    if action in RECEIPT_ACTIONS:
        return receipt(sign, values)
    if action in RETURN_ACTIONS:
        return return_segment(sign, values)
    return None, f"动作「{action}」不属于区段联签可执行范围"


def handover(
    sign: dict[str, Any], values: dict[str, Any] | None = None
) -> tuple[dict[str, Any] | None, str]:
    values = values or {}
    # 重试交接必须幂等：已经交过的区段不再生成新的交接轮次。
    if sign.get("status") in {"已交接", "审核中", "待回执", "已联签"}:
        return present_sign(sign), f"区段 {interval_text(sign)} 已于{sign.get('轮次', '')}交接，未重复交接"
    if sign.get("status") not in {"待交接"}:
        return _reject(f"区段联签 {_sign_key(sign)} 当前状态为「{sign.get('status')}」，不能交接")
    for field in ("交接人", "接收人"):
        if values.get(field):
            sign[field] = str(values[field]).strip()
    if values.get("剖面编号"):
        sign["剖面编号"] = str(values["剖面编号"]).strip()
    sign["status"] = "已交接"
    sign["pending"] = True
    sign["异常"] = False
    sign["交接时间"] = _now()
    return present_sign(sign), f"物探解释 {sign.get('材料编号')} 的 {interval_text(sign)} 已交接给剖面 {sign.get('剖面编号')}"


def request_review(
    sign: dict[str, Any], values: dict[str, Any] | None = None
) -> tuple[dict[str, Any] | None, str]:
    values = values or {}
    if sign.get("status") == "审核中":
        return present_sign(sign), (
            f"本轮正由材料 {sign.get('材料编号')}（{interval_text(sign)}）接受确认，未重复发起审核"
        )
    if sign.get("status") != "已交接":
        return _reject(
            f"区段联签 {_sign_key(sign)} 当前状态为「{sign.get('status')}」，"
            "只有已交接的区段才能发出审核请求"
        )
    if values.get("剖面编号"):
        sign["剖面编号"] = str(values["剖面编号"]).strip()
    profile = _profile(str(sign.get("剖面编号", "")))
    if profile is None:
        return _reject(f"剖面 {sign.get('剖面编号')} 不存在，无法发出审核请求")
    # 同一剖面同一时刻只能有一轮材料在接受确认，避免两份材料同时挂账。
    current_no = str(profile.get("联签编号", "")).strip()
    if current_no and current_no != _sign_key(sign):
        current = joint_store.find_by_no(current_no)
        if current is not None and current.get("status") in {"审核中", "待回执"}:
            return _reject(
                f"剖面 {sign.get('剖面编号')} 本轮正由材料 {current.get('材料编号')}"
                f"（{interval_text(current)}）接受确认，请先完成或撤回该轮联签"
            )
    # 本轮审核以这份材料为准：剖面改为关联本联签，旧轮次只留痕不再参与审核。
    profile["联签编号"] = _sign_key(sign)
    profile["审核材料编号"] = ""
    profile["审核里程(m)"] = ""
    sign["status"] = "审核中"
    sign["pending"] = True
    sign["审核轮次"] = f"{sign.get('剖面编号')}-{sign.get('轮次', '第1轮')}"
    return present_sign(sign), (
        f"已发出审核请求：本轮正由材料 {sign.get('材料编号')}（{interval_text(sign)}）"
        f"接受剖面 {sign.get('剖面编号')} 的确认"
    )


def withdraw_request(
    sign: dict[str, Any], values: dict[str, Any] | None = None
) -> tuple[dict[str, Any] | None, str]:
    values = values or {}
    if sign.get("status") == "撤回申请中":
        return present_sign(sign), (
            f"撤回申请已登记：本轮材料 {sign.get('材料编号')}（{interval_text(sign)}）"
            "仍待剖面方确认，未重复申请"
        )
    if sign.get("status") in {"待回执", "已联签"}:
        return _reject(
            f"材料 {sign.get('材料编号')}（{interval_text(sign)}）已通过审核并进入正式签发，"
            "不能直接撤回；需先撤销本轮剖面审核"
        )
    if sign.get("status") not in {"已交接", "审核中"}:
        return _reject(f"区段联签 {_sign_key(sign)} 当前状态为「{sign.get('status')}」，不能申请撤回")
    profile = _profile(str(sign.get("剖面编号", "")))
    if profile_uses_sign(profile, sign):
        return _reject(
            f"材料 {sign.get('材料编号')} 仍是剖面 {sign.get('剖面编号')} 的正式签发依据，不能申请撤回"
        )
    sign["status"] = "撤回申请中"
    sign["pending"] = True
    sign["撤回申请人"] = str(values.get("撤回申请人") or values.get("处理人") or "物探员")
    sign["撤回申请时间"] = _now()
    return present_sign(sign), (
        f"已申请撤回本轮解释：材料 {sign.get('材料编号')}（{interval_text(sign)}），"
        "等待剖面方确认，审核回复前不得签发"
    )


def confirm_withdraw(
    sign: dict[str, Any], values: dict[str, Any] | None = None
) -> tuple[dict[str, Any] | None, str]:
    if sign.get("status") == "已撤回":
        return present_sign(sign), (
            f"材料 {sign.get('材料编号')}（{interval_text(sign)}）已于{sign.get('归还时间', '')}撤回，"
            "未重复归还"
        )
    if sign.get("status") != "撤回申请中":
        return _reject(f"区段联签 {_sign_key(sign)} 当前状态为「{sign.get('status')}」，没有待确认的撤回申请")
    sign["status"] = "已撤回"
    sign["pending"] = False
    sign["归还状态"] = "已归还"
    sign["归还里程(m)"] = interval_text(sign)
    sign["归还次数"] = 1
    sign["归还时间"] = _now()
    sign["回执状态"] = "已结清"
    profile = _profile(str(sign.get("剖面编号", "")))
    if profile and profile.get("联签编号") == _sign_key(sign):
        profile["联签状态"] = "已撤回"
        profile["审核材料编号"] = ""
        profile["审核里程(m)"] = ""
        if profile.get("status") == "已提交":
            profile["status"] = "编绘中"
    return present_sign(sign), (
        f"材料 {sign.get('材料编号')}（{interval_text(sign)}）已撤回并完成归还，"
        "本轮剖面不得再据此签发"
    )


def receipt(
    sign: dict[str, Any], values: dict[str, Any] | None = None
) -> tuple[dict[str, Any] | None, str]:
    """剖面签发后的联签回执；重试只回查同一轮，不重复归还。"""
    values = values or {}
    if sign.get("status") == "已联签" and sign.get("正式用证编号"):
        return present_sign(sign), (
            f"本轮回执已于{sign.get('最近回执时间', '')}办理，正式用证 "
            f"{sign.get('正式用证编号')}（材料 {sign.get('用证材料编号')}，里程 {sign.get('用证里程(m)')}）"
            "已存在，未重复归还"
        )
    if sign.get("status") != "待回执":
        return _reject(
            f"区段联签 {_sign_key(sign)} 当前状态为「{sign.get('status')}」，"
            "只有剖面审核通过、处于待回执的联签才能办理正式用证"
        )
    profile = _profile(str(values.get("剖面编号") or sign.get("剖面编号") or ""))
    if profile is None or not profile_uses_sign(profile, sign):
        return _reject(
            f"剖面 {sign.get('剖面编号')} 尚未以材料 {sign.get('材料编号')}（{interval_text(sign)}）"
            "完成审核，不能办理联签回执"
        )
    # 正式用证必须与本轮联签的里程、材料编号一致，防止拿另一份材料顶替。
    expected_mileage = interval_text(sign)
    expected_material = str(sign.get("材料编号", ""))
    requested_mileage = str(values.get("用证里程(m)") or expected_mileage).strip()
    requested_material = str(values.get("用证材料编号") or values.get("材料编号") or expected_material).strip()
    if requested_material != expected_material or requested_mileage != expected_mileage:
        return _reject(
            f"正式用证与联签 {_sign_key(sign)} 不一致：联签材料 {expected_material}（{expected_mileage}），"
            f"回执材料 {requested_material}（{requested_mileage}）"
        )
    if str(profile.get("审核材料编号", "")) not in {"", expected_material}:
        return _reject(
            f"剖面审核记录的材料 {profile.get('审核材料编号')} 与本轮联签材料 {expected_material} 不一致"
        )
    seq = len([row for row in joint_store.rows() if row.get("正式用证编号")]) + 1
    sign["status"] = "已联签"
    sign["pending"] = False
    sign["正式用证编号"] = str(values.get("正式用证编号") or f"FZ-{datetime.now():%Y%m%d}-{seq:03d}")
    sign["用证里程(m)"] = expected_mileage
    sign["用证材料编号"] = expected_material
    sign["用证剖面编号"] = str(profile.get("剖面编号", ""))
    sign["关联审核"] = str(profile.get("关联审核", "")) or sign.get("关联审核", "")
    sign["回执状态"] = "已回执"
    sign["最近回执时间"] = _now()
    sign["回执次数"] = int(sign.get("回执次数", 0)) + 1
    # 回执即结清本轮借用：编号、里程、材料固定下来，并记一次归还。
    # 这里写“已结清”而不是“已归还”，保证这条解释不会同时显示已返还和正式签发依据。
    sign["归还状态"] = "已结清"
    sign["归还里程(m)"] = expected_mileage
    sign["归还次数"] = 1
    sign["归还时间"] = _now()
    if profile:
        profile["联签状态"] = "已联签"
        profile["正式用证编号"] = sign["正式用证编号"]
        profile["签发里程(m)"] = expected_mileage
        profile["签发材料编号"] = expected_material
    return present_sign(sign), (
        f"正式用证 {sign['正式用证编号']} 已签发：剖面 {sign.get('用证剖面编号')}，"
        f"材料 {expected_material}，里程 {expected_mileage}m"
    )


def return_segment(
    sign: dict[str, Any], values: dict[str, Any] | None = None
) -> tuple[dict[str, Any] | None, str]:
    if sign.get("归还状态") == "已归还":
        return present_sign(sign), (
            f"材料 {sign.get('材料编号')}（{sign.get('归还里程(m)') or interval_text(sign)}）"
            "已归还，未重复归还"
        )
    if sign.get("status") in {"审核中", "待回执", "撤回申请中"}:
        return _reject(
            f"材料 {sign.get('材料编号')}（{interval_text(sign)}）本轮仍在接受剖面 "
            f"{sign.get('剖面编号')} 的确认，不能一边归还一边作为签发依据"
        )
    if sign_in_formal_use(sign) is not None:
        return _reject(
            f"材料 {sign.get('材料编号')} 仍是剖面 {sign.get('剖面编号')} 的正式签发依据，不能归还"
        )
    if sign.get("status") not in {"已撤回", "已联签", "已交接", "待交接"}:
        return _reject(f"区段联签 {_sign_key(sign)} 当前状态为「{sign.get('status')}」，不能归还")
    sign["归还状态"] = "已归还"
    sign["归还里程(m)"] = interval_text(sign)
    sign["归还次数"] = 1
    sign["归还时间"] = _now()
    sign["回执状态"] = "已结清"
    return present_sign(sign), (
        f"材料 {sign.get('材料编号')}（{interval_text(sign)}）已归还，可从物探台账结清"
    )


def receipt_view(entry_id: int) -> dict[str, Any] | None:
    sign = joint_store.find(entry_id)
    if sign is None:
        return None
    row = present_sign(sign)
    row["本轮已办理"] = bool(sign.get("回执次数"))
    row["回执"] = {
        "联签编号": sign.get("联签编号", ""),
        "轮次": sign.get("轮次", ""),
        "正式用证编号": sign.get("正式用证编号", ""),
        "用证里程(m)": sign.get("用证里程(m)", ""),
        "用证材料编号": sign.get("用证材料编号", ""),
        "用证剖面编号": sign.get("用证剖面编号", sign.get("剖面编号", "")),
        "回执状态": sign.get("回执状态", "未回执"),
        "回执次数": sign.get("回执次数", 0),
        "归还次数": sign.get("归还次数", 0),
        "最近回执时间": sign.get("最近回执时间", ""),
    }
    return row


def _sign_brief(sign: dict[str, Any]) -> dict[str, Any]:
    row = present_sign(sign)
    return {
        "联签编号": row.get("联签编号", ""),
        "轮次": row.get("轮次", ""),
        "材料编号": row.get("材料编号", ""),
        "材料类型": row.get("材料类型", "处理解释"),
        "里程(m)": interval_text(sign),
        "状态": row.get("status", ""),
        "剖面编号": row.get("剖面编号", ""),
        "当前确认材料编号": row.get("当前确认材料编号", ""),
        "当前确认里程(m)": row.get("当前确认里程(m)", ""),
        "可撤回里程(m)": (
            interval_text(sign) if sign.get("status") == "审核中"
            and sign_in_formal_use(sign) is None else ""
        ),
        "正式用证编号": row.get("正式用证编号", ""),
        "用证里程(m)": row.get("用证里程(m)", ""),
        "用证材料编号": row.get("用证材料编号", ""),
        "是否正式剖面依据": row.get("是否正式剖面依据", False),
        "依据剖面编号": row.get("依据剖面编号", ""),
        "归还状态": row.get("归还状态", ""),
    }


def line_availability(line: str) -> dict[str, Any]:
    """返回一条测线的可采用区段、可撤回里程和已在正式剖面中使用的区段。"""
    signs = joint_store.by_line(line)
    briefs = [_sign_brief(sign) for sign in signs]
    available = [
        item for item, sign in zip(briefs, signs)
        if sign.get("status") in {"待交接", "已交接"}
        or (sign.get("status") == "已撤回" and sign.get("归还状态") != "已归还")
    ]
    withdrawable = [item for item in briefs if item["可撤回里程(m)"]]
    formal = [
        {
            "联签编号": item["联签编号"],
            "剖面编号": item["依据剖面编号"] or item["剖面编号"],
            "材料编号": item["用证材料编号"] or item["材料编号"],
            "里程(m)": item["用证里程(m)"] or item["里程(m)"],
            "正式用证编号": item["正式用证编号"],
        }
        for item in briefs
        if item["是否正式剖面依据"] or item["状态"] == "已联签"
    ]
    formal_mileage = [
        {
            "正式用证编号": item["正式用证编号"],
            "用证里程(m)": item["用证里程(m)"],
            "用证材料编号": item["用证材料编号"],
            "剖面编号": item["依据剖面编号"] or item["剖面编号"],
            "联签编号": item["联签编号"],
        }
        for item in briefs
        if item["正式用证编号"]
    ]
    return {
        "测线编号": line,
        "联签记录": briefs,
        "可采用区段": available,
        "可撤回区段": withdrawable,
        "可撤回里程(m)": [item["可撤回里程(m)"] for item in withdrawable],
        "正式使用区段": formal,
        "正式用证里程": formal_mileage,
        "仍在正式剖面中使用的区段": [
            item["里程(m)"] for item in briefs
            if item["是否正式剖面依据"]
        ],
    }


def process_seismic(
    seismic_id: int, values: dict[str, Any] | None = None
) -> tuple[dict[str, Any] | None, str]:
    """物探再次处理数据：核对剖面关联与可撤回里程，并登记更正材料的可用区段。"""
    values = values or {}
    survey = _seismic(seismic_id)
    if survey is None:
        return None, f"物探数据 {seismic_id} 不存在"
    line = str(survey.get("测线编号", ""))
    before = line_availability(line)
    base_sign = None
    if values.get("联签编号"):
        base_sign = joint_store.find_by_no(str(values["联签编号"]))
    if base_sign is None:
        signs = joint_store.by_line(line)
        base_sign = signs[0] if signs else None
    start = str(values.get("起始里程(m)") or "").strip() or (
        str(base_sign.get("起始里程(m)", "")) if base_sign else "0"
    )
    end = str(values.get("终止里程(m)") or "").strip() or (
        str(base_sign.get("终止里程(m)", "")) if base_sign else "0"
    )
    material = str(values.get("材料编号") or values.get("新材料编号") or "").strip()
    if not material:
        material = f"{(base_sign or {}).get('材料编号', line + '-C')}-修1"
    existing = next((row for row in joint_store.by_line(line)
                     if row.get("材料编号") == material), None)
    if existing is not None:
        # 重试处理只回查已经登记的更正材料，不重复造一条区段。
        survey["status"] = "已处理"
        survey["最近处理材料编号"] = material
        result = present_sign(existing)
        result["更正材料编号"] = material
        result["关联联签"] = before["联签记录"]
        result["可撤回里程(m)"] = before["可撤回里程(m)"]
        result["可撤回区段"] = before["可撤回区段"]
        result["仍在正式剖面中使用的区段"] = before["仍在正式剖面中使用的区段"]
        result["正式使用区段"] = before["正式使用区段"]
        result["可采用区段"] = before["可采用区段"]
        result["正式用证里程"] = before["正式用证里程"]
        return result, (
            f"更正资料 {material}（{interval_text(existing)}）此前已登记，未重复登记；"
            f"当前可撤回里程：{'、'.join(before['可撤回里程(m)']) or '无'}；"
            f"仍在正式剖面中使用：{'、'.join(before['仍在正式剖面中使用的区段']) or '无'}"
        )
    # 更正资料作为独立材料登记，不能覆盖旧解释在正式剖面中的用证记录。
    created, missing = create_sign({
        "测线编号": line,
        "材料编号": material,
        "起始里程(m)": start,
        "终止里程(m)": end,
        "剖面编号": values.get("剖面编号") or (base_sign or {}).get("剖面编号", ""),
        "所属项目": values.get("所属项目") or survey.get("备注说明", "").split("场地")[0],
        "交接人": values.get("处理人") or survey.get("处理人", ""),
        "接收人": values.get("接收人", ""),
        "轮次": values.get("轮次") or "第1轮",
        "材料类型": values.get("材料类型") or "更正资料",
        "备注说明": values.get("备注说明") or "物探重新处理后登记的更正解释区段",
    })
    if missing:
        return None, f"更正资料登记失败：{'；'.join(missing)}"
    # 旧解释尚未结清的，明确提示仍可撤回的里程。
    withdrawable = before["可撤回区段"]
    survey["status"] = "已处理"
    survey["pending"] = True
    survey["最近处理材料编号"] = material
    survey["最近处理时间"] = _now()
    after = line_availability(line)
    result = dict(created or {})
    result["关联联签"] = before["联签记录"]
    result["更正材料编号"] = material
    result["可撤回区段"] = withdrawable
    result["可撤回里程(m)"] = before["可撤回里程(m)"]
    result["仍在正式剖面中使用的区段"] = before["仍在正式剖面中使用的区段"]
    result["正式使用区段"] = before["正式使用区段"]
    result["可采用区段"] = after["可采用区段"]
    result["正式用证里程"] = after["正式用证里程"]
    message = (
        f"更正资料 {material}（{start}-{end}m）已登记为待交接区段；"
        f"当前可撤回里程：{'、'.join(before['可撤回里程(m)']) or '无'}；"
        f"仍在正式剖面中使用：{'、'.join(before['仍在正式剖面中使用的区段']) or '无'}"
    )
    return result, message


def withdraw_seismic(
    seismic_id: int, values: dict[str, Any] | None = None
) -> tuple[dict[str, Any] | None, str]:
    values = values or {}
    survey = _seismic(seismic_id)
    if survey is None:
        return None, f"物探数据 {seismic_id} 不存在"
    line = str(survey.get("测线编号", ""))
    sign = None
    sign_no = str(values.get("联签编号") or "").strip()
    material = str(values.get("材料编号") or "").strip()
    if sign_no:
        sign = joint_store.find_by_no(sign_no)
    elif material:
        sign = next((row for row in joint_store.by_line(line)
                     if row.get("材料编号") == material), None)
    else:
        # 默认撤回“正在被剖面确认”的第一次交接解释，其次才是已交接未确认的。
        for wanted in ("审核中", "撤回申请中", "已交接"):
            sign = next((row for row in joint_store.by_line(line)
                         if row.get("status") == wanted), None)
            if sign is not None:
                break
    if sign is None:
        return None, f"测线 {line} 没有可撤回的联签解释"
    entry, message = withdraw_request(sign, values)
    if entry is None:
        return None, message
    entry["关联联签"] = line_availability(line)["联签记录"]
    entry["可撤回区段"] = line_availability(line)["可撤回区段"]
    entry["可撤回里程(m)"] = line_availability(line)["可撤回里程(m)"]
    return entry, message


def profile_joint_info(profile: dict[str, Any]) -> dict[str, Any] | None:
    """剖面详情里附带本轮联签和确认材料，未联签的历史剖面返回 None。"""
    sign_no = str(profile.get("联签编号", "")).strip()
    if not sign_no:
        return None
    sign = joint_store.find_by_no(sign_no)
    if sign is None:
        return None
    row = present_sign(sign)
    return {
        "联签编号": row.get("联签编号", ""),
        "联签状态": row.get("status", ""),
        "轮次": row.get("轮次", ""),
        "材料编号": row.get("材料编号", ""),
        "里程(m)": interval_text(sign),
        "当前确认材料编号": row.get("当前确认材料编号", ""),
        "当前确认里程(m)": row.get("当前确认里程(m)", ""),
        "是否正式剖面依据": row.get("是否正式剖面依据", False),
        "正式用证编号": row.get("正式用证编号", ""),
        "用证里程(m)": row.get("用证里程(m)", ""),
        "用证材料编号": row.get("用证材料编号", ""),
        "可撤回里程(m)": (
            interval_text(sign) if sign.get("status") == "审核中"
            and sign_in_formal_use(sign) is None else ""
        ),
        "关联审核": sign.get("关联审核", ""),
    }
