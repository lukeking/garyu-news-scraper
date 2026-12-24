"""cold-review.yml 的審核段檢查只出聲：那一步出錯不能讓 main 的 required check 失敗。"""
import os

import yaml

_WF = os.path.join(os.path.dirname(__file__), "..", "..", ".github", "workflows", "cold-review.yml")


def test_the_review_section_step_cannot_fail_the_required_job():
    with open(_WF, encoding="utf-8") as f:
        steps = yaml.safe_load(f)["jobs"]["cold-review"]["steps"]
    [step] = [s for s in steps if "check_pr_review_section.py" in s.get("run", "")]
    assert step.get("continue-on-error") is True, "少了它，這一步出錯（抓不到腳本、checker exit 1）就會擋住每個 PR 的 merge"
