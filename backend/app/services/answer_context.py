from dataclasses import dataclass
from threading import Lock
from time import monotonic


CONTEXT_TTL_SECONDS = 15 * 60


@dataclass(frozen=True)
class ActiveAnswerContext:
    document_id: int
    pending_question: str


_contexts: dict[int, tuple[float, ActiveAnswerContext]] = {}
_lock = Lock()


def get_answer_context(user_id: int) -> ActiveAnswerContext | None:
    now = monotonic()
    with _lock:
        entry = _contexts.get(user_id)
        if entry is None:
            return None
        expires_at, context = entry
        if expires_at <= now:
            _contexts.pop(user_id, None)
            return None
        return context


def set_answer_context(
    user_id: int,
    *,
    document_id: int,
    pending_question: str,
) -> None:
    with _lock:
        _contexts[user_id] = (
            monotonic() + CONTEXT_TTL_SECONDS,
            ActiveAnswerContext(document_id, pending_question),
        )


def clear_answer_context(user_id: int) -> None:
    with _lock:
        _contexts.pop(user_id, None)


def clear_all_answer_contexts() -> None:
    with _lock:
        _contexts.clear()
