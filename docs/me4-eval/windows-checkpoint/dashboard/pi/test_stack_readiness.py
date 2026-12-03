"""Startup announcements must never claim readiness before the real checks."""
import unittest
from unittest.mock import AsyncMock, patch

import stack_readiness


class StartupReadinessTests(unittest.IsolatedAsyncioTestCase):
    async def test_announces_ready_after_memory_and_rag_recover(self):
        events = []
        memory = AsyncMock(side_effect=[RuntimeError("memory not ready"), None, None])

        async def announce(text):
            events.append(text)

        def report(blockers, state):
            events.append((blockers, state))

        with (
            patch.object(stack_readiness, "http_ready", new_callable=AsyncMock),
            patch.object(stack_readiness, "probe_tasks", new_callable=AsyncMock),
            patch.object(stack_readiness, "probe_rag", side_effect=[ValueError("missing image"), None]) as rag,
        ):
            await stack_readiness.wait_for_stack(lambda: True, lambda: True, memory, announce, report, delay=0)

        self.assertEqual(rag.await_count, 2)
        self.assertEqual(events, [
            stack_readiness.STARTING_GREETING,
            (("memory",), "waiting"),
            (("cited visual RAG answer",), "waiting"),
            ((), "ready"),
            stack_readiness.READY_GREETING,
        ])

    async def test_stops_after_initial_check_and_three_retries(self):
        memory = AsyncMock(side_effect=RuntimeError("memory not ready"))
        announce = AsyncMock()
        events = []

        with (
            patch.object(stack_readiness, "http_ready", new_callable=AsyncMock),
            patch.object(stack_readiness, "probe_tasks", new_callable=AsyncMock,
                         side_effect=ValueError("tasks not ready")),
            patch.object(stack_readiness, "probe_rag", new_callable=AsyncMock) as rag,
        ):
            await stack_readiness.wait_for_stack(
                lambda: True, lambda: True, memory, announce,
                lambda blockers, state: events.append((blockers, state)), delay=0,
            )

        self.assertEqual(memory.await_count, 4)
        rag.assert_not_awaited()
        self.assertEqual(events[-1], (("report tasks", "memory"), "readiness_failed"))
        self.assertEqual(announce.await_count, 2)
        self.assertEqual(announce.await_args.args[0],
                         "I stopped the startup checks after three retries. These checks failed: report tasks, memory.")
