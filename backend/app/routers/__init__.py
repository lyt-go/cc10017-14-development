"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import joint_sign, resource

# 联签路由含 /api/joint_sign/availability 等固定路径，必须排在资源路由
# （含 /api/{module}/{entry_id}）之前，否则会被动态段抢先匹配。
ROUTERS = [joint_sign, resource]
