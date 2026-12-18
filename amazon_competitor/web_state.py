"""Keep the latest live report and analysis available across browser sessions."""

import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from uuid import uuid4


class WorkspaceState:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = Lock()
        self.progress = {}
        self.steps = []

    def set_progress(self, kind, message=None):
        with self.lock:
            if message:
                if kind == "research":
                    if kind not in self.progress:
                        self.steps = []
                    self.steps.append(message)
                self.progress[kind] = message
            else:
                self.progress.pop(kind, None)

    def activity(self):
        with self.lock:
            return {"progress": self.progress.copy(), "steps": self.steps.copy()}

    def _read(self):
        try:
            record = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return record if isinstance(record, dict) else {}

    def _write(self, record):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with NamedTemporaryFile(encoding="utf-8", mode="w", suffix=".tmp", dir=self.path.parent,
                                   delete=False) as stream:
                temporary = Path(stream.name)
                json.dump(record, stream, ensure_ascii=False)
            temporary.replace(self.path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def snapshot(self):
        with self.lock:
            return {**self._read(), "progress": self.progress.copy()}

    def save_report(self, report):
        record = {**report, "workspace_id": uuid4().hex}
        with self.lock:
            self._write({"report": record})
        return record

    def save_analysis(self, workspace_id, result, asins):
        with self.lock:
            current = self._read()
            report = current.get("report") or {}
            if workspace_id != report.get("workspace_id"):
                return
            current["analysis"] = {**result, "asins": asins}
            self._write(current)
