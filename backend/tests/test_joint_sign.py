"""区段联签业务流程测试：交接、审核请求、撤回、正式用证与可用区段。

场景对应 WT-L01 的两份处理资料：
  LJ-WT-L01-01：20-40m（第一批解释，交 PM-A-N2）
  LJ-WT-L01-02：40-60m（第二批解释，交 PM-A-S）
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.joint_signs import joint_store
from app.main import app
from app.store import store

client = TestClient(app)


@pytest.fixture(autouse=True)
def reset_state():
    """每个用例重建内存数据，避免动作流转互相污染。"""
    from app import joint_signs
    from app.seed import SEED_ROWS

    store._tables = {name: [dict(row) for row in rows] for name, rows in SEED_ROWS.items()}
    joint_signs.joint_store._rows = [dict(row) for row in joint_signs.SEED_JOINT_SIGNS]
    yield


def act(module: str, entry_id: int, action: str, **values):
    return client.post(
        f"/api/{module}/{entry_id}/actions",
        json={"action": action, "values": values},
    ).json()


def submit_profile(profile_id: int = 3) -> None:
    client.post(f"/api/profile_section/{profile_id}/actions", json={"action": "提交剖面"})


class TestJointSignLedger:
    def test_wt_l01_has_two_material_records(self):
        rows = joint_store.by_line("WT-L01")
        assert {row["材料编号"] for row in rows} == {"WT-L01-C1", "WT-L01-C2"}
        assert {(row["起始里程(m)"], row["终止里程(m)"]) for row in rows} == {
            ("20", "40"), ("40", "60")}

    def test_list_and_detail_endpoints(self):
        listing = client.get("/api/joint_sign?测线编号=WT-L01").json()
        assert listing["total"] == 2
        detail = client.get("/api/joint_sign/1").json()
        assert detail["本轮材料编号"] == "WT-L01-C1"
        assert detail["本轮里程(m)"] == "20-40"

    def test_create_rejects_duplicate_material(self):
        result = client.post("/api/joint_sign", json={"values": {
            "测线编号": "WT-L01", "材料编号": "WT-L01-C1",
            "起始里程(m)": "20", "终止里程(m)": "40",
        }}).json()
        assert result["ok"] is False

    def test_old_profile_keeps_scale_and_endpoints(self):
        old = client.get("/api/profile_section/1").json()
        assert old["status"] == "已审核"
        assert old["水平比例尺"] == "1:500"
        assert old["垂直比例尺"] == "1:200"
        assert old["端点"] == {"剖面起点": "ZK-A1", "剖面终点": "ZK-A2"}
        assert old["联签"] is None


class TestReviewCycle:
    def test_handover_is_idempotent(self):
        first = act("seismic_survey", 1, "交接区段", 联签编号="LJ-WT-L01-02")
        second = act("seismic_survey", 1, "交接区段", 联签编号="LJ-WT-L01-02")
        assert first["ok"] and second["ok"]
        assert "未重复交接" in second["message"]

    def test_both_sides_identify_current_material(self):
        submit_profile()
        review = act("joint_sign", 1, "发出审核请求")
        assert review["ok"]
        profile = client.get("/api/profile_section/3").json()
        sign = client.get("/api/joint_sign/1").json()
        assert profile["联签"]["当前确认材料编号"] == "WT-L01-C1"
        assert sign["当前确认材料编号"] == "WT-L01-C1"
        assert profile["联签"]["当前确认里程(m)"] == sign["当前确认里程(m)"] == "20-40"

    def test_withdraw_request_blocks_approval(self):
        submit_profile()
        act("joint_sign", 1, "发出审核请求")
        withdraw = act("seismic_survey", 1, "撤回申请")
        assert withdraw["ok"]
        approval = act("profile_section", 3, "审核通过")
        assert approval["ok"] is False
        assert "撤回" in approval["message"]
        profile = client.get("/api/profile_section/3").json()
        assert profile["status"] != "已审核"
        assert profile["联签"]["当前确认材料编号"] == "WT-L01-C1"

    def test_withdrawn_material_cannot_be_returned_twice(self):
        submit_profile()
        act("joint_sign", 1, "发出审核请求")
        act("seismic_survey", 1, "撤回申请")
        assert act("joint_sign", 1, "确认撤回")["ok"]
        second = act("joint_sign", 1, "确认撤回")
        assert second["ok"]
        assert "未重复归还" in second["message"]
        assert client.get("/api/joint_sign/1").json()["归还次数"] == 1

    def test_return_blocked_while_under_review(self):
        submit_profile()
        act("joint_sign", 1, "发出审核请求")
        result = act("joint_sign", 1, "归还区段")
        assert result["ok"] is False
        assert "确认" in result["message"]


class TestFormalReceipt:
    def _approve(self):
        submit_profile()
        act("joint_sign", 1, "发出审核请求")
        assert act("profile_section", 3, "审核通过")["ok"]

    def test_approval_links_joint_sign(self):
        self._approve()
        profile = client.get("/api/profile_section/3").json()
        assert profile["status"] == "已审核"
        assert profile["联签编号"] == "LJ-WT-L01-01"
        assert profile["审核材料编号"] == "WT-L01-C1"
        assert profile["审核里程(m)"] == "20-40"
        sign = client.get("/api/joint_sign/1").json()
        assert sign["status"] == "待回执"
        assert sign["关联审核"] == profile["关联审核"]

    def test_receipt_must_match_material_and_mileage(self):
        self._approve()
        wrong = act("seismic_survey", 1, "联签回执",
                    联签编号="LJ-WT-L01-01", 用证材料编号="WT-L01-C2", **{"用证里程(m)": "40-60"})
        assert wrong["ok"] is False
        assert "不一致" in wrong["message"]
        good = act("seismic_survey", 1, "联签回执", 联签编号="LJ-WT-L01-01")
        assert good["ok"]
        assert good["entry"]["正式用证编号"]
        assert good["entry"]["用证材料编号"] == "WT-L01-C1"
        assert good["entry"]["用证里程(m)"] == "20-40"

    def test_receipt_retry_returns_same_round(self):
        self._approve()
        first = act("seismic_survey", 1, "联签回执", 联签编号="LJ-WT-L01-01")
        second = act("seismic_survey", 1, "联签回执", 联签编号="LJ-WT-L01-01")
        assert second["ok"]
        assert "未重复归还" in second["message"]
        receipt = client.get("/api/joint_sign/1/receipt").json()
        assert receipt["本轮已办理"] is True
        assert receipt["回执次数"] == 1
        assert receipt["回执"]["正式用证编号"] == first["entry"]["正式用证编号"]
        assert receipt["回执"]["归还次数"] == 1

    def test_formal_use_and_return_are_exclusive(self):
        self._approve()
        act("seismic_survey", 1, "联签回执", 联签编号="LJ-WT-L01-01")
        sign = client.get("/api/joint_sign/1").json()
        assert sign["是否正式剖面依据"] is True
        assert sign["是否已用于正式交付"] is True
        # 已进入正式交付的解释不会再显示成“已返还”退回物探台账。
        assert sign["是否已归还"] is False
        assert sign["归还状态"] == "已结清"
        availability = client.get("/api/joint_sign/availability?line=WT-L01").json()
        assert availability["可撤回里程(m)"] == []
        assert availability["仍在正式剖面中使用的区段"] == ["20-40"]


class TestSeismicReprocess:
    def test_reprocess_returns_withdrawable_and_formal_segments(self):
        submit_profile()
        act("joint_sign", 1, "发出审核请求")
        result = act("seismic_survey", 1, "处理数据",
                     材料编号="WT-L01-C1-修1", **{"起始里程(m)": "20", "终止里程(m)": "40"})
        assert result["ok"]
        entry = result["entry"]
        assert entry["更正材料编号"] == "WT-L01-C1-修1"
        assert entry["可撤回里程(m)"] == ["20-40"]
        assert entry["仍在正式剖面中使用的区段"] == []

    def test_formal_segment_reported_after_receipt(self):
        submit_profile()
        act("joint_sign", 1, "发出审核请求")
        act("profile_section", 3, "审核通过")
        act("seismic_survey", 1, "联签回执", 联签编号="LJ-WT-L01-01")
        availability = client.get("/api/joint_sign/availability?line=WT-L01").json()
        assert availability["正式用证里程"][0]["用证里程(m)"] == "20-40"
        assert availability["仍在正式剖面中使用的区段"] == ["20-40"]
        assert availability["可撤回里程(m)"] == []


class TestCorrectedMaterialFlow:
    def test_full_corrected_flow(self):
        """审核未回复时处理更正资料、撤回旧解释并改用更正材料签发。"""
        submit_profile()
        assert act("joint_sign", 1, "发出审核请求")["ok"]
        assert act("seismic_survey", 1, "撤回申请")["ok"]
        assert act("profile_section", 3, "审核通过")["ok"] is False

        reprocess = act("seismic_survey", 1, "处理数据",
                        材料编号="WT-L01-C1-修1", **{"起始里程(m)": "20", "终止里程(m)": "40"})
        assert reprocess["ok"]
        assert act("joint_sign", 1, "确认撤回")["ok"]

        new_sign = client.get("/api/joint_sign?keyword=WT-L01-C1-修1").json()["items"][0]
        assert act("joint_sign", new_sign["id"], "交接区段")["ok"]
        assert act("joint_sign", new_sign["id"], "发出审核请求")["ok"]

        approval = act("profile_section", 3, "审核通过")
        assert approval["ok"], approval["message"]
        profile = client.get("/api/profile_section/3").json()
        assert profile["联签编号"] == new_sign["联签编号"]
        assert profile["审核材料编号"] == "WT-L01-C1-修1"

        receipt = act("seismic_survey", 1, "联签回执", 联签编号=new_sign["联签编号"])
        assert receipt["ok"], receipt["message"]
        assert receipt["entry"]["用证材料编号"] == "WT-L01-C1-修1"
        assert receipt["entry"]["用证里程(m)"] == "20-40"

        availability = client.get("/api/joint_sign/availability?line=WT-L01").json()
        assert availability["正式用证里程"][0]["用证材料编号"] == "WT-L01-C1-修1"
        assert availability["仍在正式剖面中使用的区段"] == ["20-40"]
