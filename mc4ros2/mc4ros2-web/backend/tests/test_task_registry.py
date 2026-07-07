"""Tests for TaskRegistry cancel functionality."""

import asyncio

from app.ws.task_registry import TaskRegistry


def test_cancel_nonexistent_returns_false():
    registry = TaskRegistry()
    assert registry.cancel("no-such-session", "A") is False


def test_get_returns_none_for_missing():
    registry = TaskRegistry()
    assert registry.get("x", "A") is None


def test_cancel_running_task_returns_true():
    async def _test():
        registry = TaskRegistry()

        async def sleeper():
            await asyncio.sleep(10)

        task = asyncio.create_task(sleeper())
        # Let task start (enter its first await point)
        await asyncio.sleep(0)
        registry.register("s1", "A", task)

        result = registry.cancel("s1", "A")
        assert result is True

        # Wait for the task to be done
        try:
            await task
        except asyncio.CancelledError:
            pass
        assert task.cancelled()

    asyncio.run(_test())


def test_cancel_completed_task_returns_false():
    async def _test():
        registry = TaskRegistry()

        async def quick():
            return 42

        task = asyncio.create_task(quick())
        registry.register("s1", "A", task)
        await task  # let it finish

        assert registry.cancel("s1", "A") is False

    asyncio.run(_test())


def test_remove_clears_entry():
    async def _test():
        registry = TaskRegistry()

        async def noop():
            pass

        task = asyncio.create_task(noop())
        registry.register("s1", "A", task)
        await task
        registry.remove("s1", "A")
        assert registry.get("s1", "A") is None

    asyncio.run(_test())


def test_register_replaces_running_task():
    async def _test():
        registry = TaskRegistry()

        async def first():
            await asyncio.sleep(10)

        async def second():
            return "done"

        t1 = asyncio.create_task(first())
        # Let t1 start
        await asyncio.sleep(0)
        registry.register("s1", "A", t1)

        t2 = asyncio.create_task(second())
        registry.register("s1", "A", t2)  # should cancel t1

        try:
            await t1
        except asyncio.CancelledError:
            pass
        await t2

        assert t1.cancelled()
        assert registry.get("s1", "A") is t2

    asyncio.run(_test())
