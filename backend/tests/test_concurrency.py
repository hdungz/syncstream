"""Giới hạn request đồng thời (app/concurrency.py): không vượt số kết nối pool, /healthz không xếp hàng."""

import asyncio

from app.concurrency import ConcurrencyLimit


def _run(limit, paths):
    state = {"now": 0, "peak": 0}
    gate = asyncio.Event()

    async def inner(scope, receive, send):
        state["now"] += 1
        state["peak"] = max(state["peak"], state["now"])
        if scope["path"] != "/healthz":
            await gate.wait()
        state["now"] -= 1

    app = ConcurrencyLimit(inner, limit=limit)

    async def main():
        tasks = [asyncio.create_task(app({"type": "http", "path": p}, None, None)) for p in paths]
        await asyncio.sleep(0.05)
        during = dict(state)
        gate.set()
        await asyncio.gather(*tasks)
        return during

    return asyncio.run(main())


def test_requests_beyond_limit_wait_instead_of_running():
    during = _run(3, ["/api/x"] * 10)
    assert during["now"] == 3 and during["peak"] == 3


def test_healthz_is_not_queued_behind_busy_requests():
    during = _run(2, ["/api/x"] * 5 + ["/healthz"])
    # 2 request API đang chạy (chiếm hết suất); /healthz vẫn chạy xong ngay
    assert during["now"] == 2 and during["peak"] == 3
