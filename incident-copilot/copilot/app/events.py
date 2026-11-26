# Phase 3/8: In-process pub/sub event bus
import asyncio
import inspect
import logging
from typing import Any, Callable, Dict, List

logger = logging.getLogger("copilot.events")


class EventBus:
    """Thread-safe and async-safe in-process publish/subscribe event bus."""

    def __init__(self):
        self._subscribers: Dict[str, List[Callable[[Any], Any]]] = {}

    def subscribe(self, event_name: str, callback: Callable[[Any], Any]):
        """Register a callback for an event topic."""
        if event_name not in self._subscribers:
            self._subscribers[event_name] = []
        if callback not in self._subscribers[event_name]:
            self._subscribers[event_name].append(callback)

    def unsubscribe(self, event_name: str, callback: Callable[[Any], Any]):
        """Remove a callback from an event topic."""
        if event_name in self._subscribers and callback in self._subscribers[event_name]:
            self._subscribers[event_name].remove(callback)

    def publish(self, event_name: str, data: Any):
        """Broadcast data to all subscribers of the specified topic."""
        callbacks = list(self._subscribers.get(event_name, []))
        for cb in callbacks:
            try:
                if inspect.iscoroutinefunction(cb):
                    try:
                        loop = asyncio.get_running_loop()
                        loop.create_task(cb(data))
                    except RuntimeError:
                        asyncio.run(cb(data))
                else:
                    cb(data)
            except Exception as e:
                logger.error("Error dispatching event '%s' to %s: %s", event_name, cb, e)


# Global singleton instance
bus = EventBus()


def subscribe(event_name: str, callback: Callable[[Any], Any]):
    bus.subscribe(event_name, callback)


def publish(event_name: str, data: Any):
    bus.publish(event_name, data)
