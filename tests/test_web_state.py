from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from amazon_competitor.web_state import WorkspaceState


class WorkspaceStateTest(unittest.TestCase):
    def test_report_and_analysis_survive_new_server_instance(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "workspace.json"
            state = WorkspaceState(path)
            report = state.save_report({"keyword": "升降桌", "products": [{"asin": "B000000001"}]})
            state.set_progress("analysis", "分析中")
            self.assertEqual(state.snapshot()["progress"], {"analysis": "分析中"})
            state.save_analysis(report["workspace_id"], {"count": 1, "summary": "中文结果"}, ["B000000001"])
            reopened = WorkspaceState(path).snapshot()
            self.assertEqual(reopened["report"], report)
            self.assertEqual(reopened["analysis"], {"count": 1, "summary": "中文结果", "asins": ["B000000001"]})
            self.assertEqual(reopened["progress"], {})

    def test_late_analysis_cannot_replace_newer_report(self):
        with TemporaryDirectory() as directory:
            state = WorkspaceState(Path(directory) / "workspace.json")
            previous = state.save_report({"keyword": "previous", "products": []})
            current = state.save_report({"keyword": "current", "products": []})
            state.save_analysis(previous["workspace_id"], {"summary": "旧调研"}, ["B000000001"])
            self.assertEqual(state.snapshot(), {"report": current, "progress": {}})

    def test_activity_only_includes_current_research(self):
        state = WorkspaceState("unused")
        state.set_progress("research", "首次")
        state.set_progress("research", "正在重试")
        self.assertEqual(state.activity()["steps"], ["首次", "正在重试"])
        state.set_progress("research")
        state.set_progress("research", "第二次")
        self.assertEqual(state.activity()["steps"], ["第二次"])
