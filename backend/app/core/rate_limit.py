"""进程内滑动窗口限流，用于公开签到接口防刷。

多进程部署时每个进程独立计数，只作为轻量兜底，不替代网关限流。
"""
import threading
import time

lock = threading.Lock()
_hits: dict[str, list[float]] = {}
_MAX_KEYS = 4096


def allow(key: str, limit: int, window_seconds: int = 60) -> bool:
    now = time.monotonic()
    with lock:
        if len(_hits) > _MAX_KEYS:
            for stale in [k for k, times in _hits.items()
                          if not times or now - times[-1] >= window_seconds]:
                del _hits[stale]
        times = [t for t in _hits.get(key, []) if now - t < window_seconds]
        if len(times) >= limit:
            _hits[key] = times
            return False
        times.append(now)
        _hits[key] = times
        return True


def reset() -> None:
    """清空计数，仅供测试使用。"""
    with lock:
        _hits.clear()
