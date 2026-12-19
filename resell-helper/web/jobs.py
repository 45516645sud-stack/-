"""[조사 시작]을 백그라운드 스레드에서 돌리고 진행 상황을 기억한다.

※ 진행 상황을 메모리에 두므로 서버는 프로세스 1개(uvicorn --workers 1)로 실행한다.
"""
from __future__ import annotations

import threading
import time
from dataclasses import asdict, dataclass, field

from core.pipeline import run_survey


@dataclass
class JobState:
    running: bool = False
    message: str = "대기 중"
    current: int = 0
    total: int = 0
    started_at: float | None = None
    finished_at: float | None = None
    summary: dict | None = None
    error: str | None = None
    log: list[str] = field(default_factory=list)


class SurveyJob:
    def __init__(self):
        self._lock = threading.Lock()
        self.state = JobState()

    def snapshot(self) -> dict:
        with self._lock:
            d = asdict(self.state)
        d["log"] = d["log"][-30:]
        return d

    def _progress(self, msg: str, i: int, n: int) -> None:
        with self._lock:
            self.state.message, self.state.current, self.state.total = msg, i, n
            self.state.log.append(f"{time.strftime('%H:%M:%S')} {msg}")

    def start(self) -> bool:
        """이미 돌고 있으면 False."""
        with self._lock:
            if self.state.running:
                return False
            self.state = JobState(running=True, message="시작", started_at=time.time())
        threading.Thread(target=self._run, daemon=True, name="survey").start()
        return True

    def _run(self) -> None:
        summary, error = None, None
        try:
            summary = run_survey(self._progress)
        except Exception as e:  # 화면에 보여줄 수 있게 기록
            error = f"{type(e).__name__}: {e}"
        with self._lock:
            self.state.running = False
            self.state.finished_at = time.time()
            self.state.summary, self.state.error = summary, error
            self.state.message = "오류" if error else "완료"


survey_job = SurveyJob()
