"""区段联签接口：台账查询、交接、审核请求、撤回、回执和测线可用区段。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from app.schemas import ActionPayload, ActionResult, EntryPayload, PageResult
from app.services import joint_sign as joint_service

router = APIRouter(prefix="/api/joint_sign", tags=["区段联签"])

LIST_FIELDS = ["联签编号", "剖面编号", "测线编号", "材料编号", "所属项目"]


@router.get("", response_model=PageResult[dict])
def list_signs(
    request: Request,
    keyword: str | None = Query(default=None),
    status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=200),
) -> PageResult[dict]:
    filters = {
        key: value.strip()
        for key, value in request.query_params.items()
        if key in LIST_FIELDS and value.strip()
    }
    items, total = joint_service.list_signs(
        filters=filters, keyword=keyword, status=status, page=page, size=size)
    return PageResult(items=items, total=total, page=page, size=size)


@router.get("/availability", response_model=dict)
def availability(
    line: str = Query(..., description="测线编号，例如 WT-L01"),
) -> dict[str, Any]:
    """按测线返回可采用区段、可撤回里程和仍在正式剖面中使用的区段。"""
    return joint_service.line_availability(line)


@router.post("", response_model=ActionResult)
def create_sign(payload: EntryPayload) -> ActionResult:
    entry, missing = joint_service.create_sign(payload.values)
    if missing:
        return ActionResult(ok=False, message=f"联签登记失败：{'；'.join(missing)}")
    return ActionResult(ok=True, message="区段联签已登记", entry=entry)


@router.get("/{entry_id}", response_model=dict)
def get_sign(entry_id: int) -> dict[str, Any]:
    entry = joint_service.get_sign(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"区段联签 {entry_id} 不存在")
    return entry


@router.get("/{entry_id}/receipt", response_model=dict)
def get_receipt(entry_id: int) -> dict[str, Any]:
    """联签回执查询：重试时回查同一轮是否已经办理。"""
    entry = joint_service.receipt_view(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"区段联签 {entry_id} 不存在")
    return entry


@router.post("/{entry_id}/actions", response_model=ActionResult)
def run_action(entry_id: int, payload: ActionPayload) -> ActionResult:
    values = dict(payload.values or {})
    if payload.remark:
        values.setdefault("备注说明", payload.remark)
    entry, message = joint_service.run_action(entry_id, payload.action.strip(), values)
    return ActionResult(ok=entry is not None, message=message, entry=entry)
