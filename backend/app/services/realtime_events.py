from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
import threading
from uuid import UUID, uuid4

from fastapi import Request
from sqlalchemy import event as sa_event
from sqlalchemy.orm import Session

from app.core.policy import UserContext

MAX_CONNECTIONS_PER_ACCOUNT = 8
SUBSCRIBER_QUEUE_SIZE = 64
PENDING_EVENTS_KEY = "_pending_realtime_events"
PENDING_DISCONNECTS_KEY = "_pending_realtime_disconnects"
BROKER_OVERRIDE_KEY = "_realtime_broker"


@dataclass(frozen=True)
class RealtimeEvent:
    kind: str
    tenant_id: UUID
    site_id: UUID
    action: str = ""
    actor_side: str | None = None
    building_id: UUID | None = None
    unit_id: UUID | None = None
    chat_id: UUID | None = None
    recipient_account_id: UUID | None = None
    resident_account_id: UUID | None = None
    staff_account_id: UUID | None = None
    supervisor_building_id: UUID | None = None
    broadcast_support_building_id: UUID | None = None
    broadcast_support_site: bool = False

    def to_payload(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "kind": self.kind,
            "action": self.action,
            "ts": datetime.now(UTC).isoformat(),
        }
        if self.actor_side is not None:
            payload["actor_side"] = self.actor_side
        if self.chat_id is not None:
            payload["chat_id"] = str(self.chat_id)
        if self.unit_id is not None:
            payload["unit_id"] = str(self.unit_id)
        if self.building_id is not None:
            payload["building_id"] = str(self.building_id)
        return payload


@dataclass(frozen=True)
class RealtimeSubscription:
    subscription_id: str
    tenant_id: UUID
    site_id: UUID
    account_id: UUID
    auth_session_id: UUID | None
    is_resident: bool
    resident_unit_ids: frozenset[UUID]
    is_support_staff: bool
    support_building_ids: frozenset[UUID]
    supervisor_building_ids: frozenset[UUID]
    is_site_support_supervisor: bool
    loop: asyncio.AbstractEventLoop
    queue: asyncio.Queue[dict[str, object] | None]


def _enqueue_latest(queue: asyncio.Queue[dict[str, object] | None], item: dict[str, object] | None) -> None:
    if queue.full():
        try:
            queue.get_nowait()
        except asyncio.QueueEmpty:
            pass
    try:
        queue.put_nowait(item)
    except asyncio.QueueFull:
        pass


def _close_subscriptions(subscriptions: list[RealtimeSubscription]) -> None:
    for sub in subscriptions:
        if not sub.loop.is_closed():
            sub.loop.call_soon_threadsafe(_enqueue_latest, sub.queue, None)


class RealtimeEventBroker:
    def __init__(self, *, max_connections_per_account: int = MAX_CONNECTIONS_PER_ACCOUNT):
        self._lock = threading.Lock()
        self._subscribers: dict[tuple[UUID, UUID], dict[str, RealtimeSubscription]] = {}
        self._per_account: dict[UUID, list[tuple[tuple[UUID, UUID], str]]] = {}
        self._max_per_account = max(1, max_connections_per_account)

    def subscribe(
        self,
        context: UserContext,
        loop: asyncio.AbstractEventLoop,
        *,
        auth_session_id: UUID | None = None,
    ) -> RealtimeSubscription:
        site_id = context.assert_active_site()
        is_resident = "resident" in context.roles and context.resident_person_id is not None
        resident_unit_ids = frozenset(context.resident_units_for("requests")) if is_resident else frozenset()
        support_grants = [
            grant for grant in context.role_grants if grant.role in {"cskh", "director", "admin"}
        ]
        is_site_support_supervisor = any(
            grant.building_id is None and grant.role in {"director", "admin"}
            for grant in support_grants
        )
        supervisor_building_ids = frozenset(
            grant.building_id
            for grant in support_grants
            if grant.building_id is not None and grant.role in {"director", "admin"}
        )
        support_building_ids = frozenset(
            grant.building_id for grant in support_grants if grant.building_id is not None
        )
        is_support_staff = is_site_support_supervisor or bool(support_building_ids)
        scope_key = (context.tenant_id, site_id)
        subscription = RealtimeSubscription(
            subscription_id=uuid4().hex,
            tenant_id=context.tenant_id,
            site_id=site_id,
            account_id=context.account_id,
            auth_session_id=auth_session_id,
            is_resident=is_resident,
            resident_unit_ids=resident_unit_ids,
            is_support_staff=is_support_staff,
            support_building_ids=support_building_ids,
            supervisor_building_ids=supervisor_building_ids,
            is_site_support_supervisor=is_site_support_supervisor,
            loop=loop,
            queue=asyncio.Queue(maxsize=SUBSCRIBER_QUEUE_SIZE),
        )
        evicted: list[RealtimeSubscription] = []
        with self._lock:
            bucket = self._subscribers.setdefault(scope_key, {})
            bucket[subscription.subscription_id] = subscription
            account_entries = self._per_account.setdefault(context.account_id, [])
            account_entries.append((scope_key, subscription.subscription_id))
            while len(account_entries) > self._max_per_account:
                old_scope, old_id = account_entries.pop(0)
                old_bucket = self._subscribers.get(old_scope)
                if old_bucket is not None:
                    old_sub = old_bucket.pop(old_id, None)
                    if old_sub is not None:
                        evicted.append(old_sub)
                    if not old_bucket:
                        self._subscribers.pop(old_scope, None)
        _close_subscriptions(evicted)
        return subscription

    def unsubscribe(self, subscription: RealtimeSubscription) -> None:
        scope_key = (subscription.tenant_id, subscription.site_id)
        with self._lock:
            bucket = self._subscribers.get(scope_key)
            if bucket is not None:
                bucket.pop(subscription.subscription_id, None)
                if not bucket:
                    self._subscribers.pop(scope_key, None)
            account_entries = self._per_account.get(subscription.account_id)
            if account_entries is not None:
                remaining = [item for item in account_entries if item[1] != subscription.subscription_id]
                if remaining:
                    self._per_account[subscription.account_id] = remaining
                else:
                    self._per_account.pop(subscription.account_id, None)

    def disconnect_account(self, account_id: UUID) -> int:
        evicted: list[RealtimeSubscription] = []
        with self._lock:
            entries = self._per_account.pop(account_id, ())
            for scope_key, sub_id in entries:
                bucket = self._subscribers.get(scope_key)
                if bucket is not None:
                    sub = bucket.pop(sub_id, None)
                    if sub is not None:
                        evicted.append(sub)
                    if not bucket:
                        self._subscribers.pop(scope_key, None)
        _close_subscriptions(evicted)
        return len(evicted)

    def disconnect_session(self, account_id: UUID, auth_session_id: UUID) -> int:
        evicted: list[RealtimeSubscription] = []
        with self._lock:
            entries = self._per_account.get(account_id, ())
            remaining: list[tuple[tuple[UUID, UUID], str]] = []
            for scope_key, sub_id in entries:
                bucket = self._subscribers.get(scope_key)
                sub = bucket.get(sub_id) if bucket is not None else None
                if sub is not None and sub.auth_session_id == auth_session_id:
                    bucket.pop(sub_id, None)
                    evicted.append(sub)
                    if not bucket:
                        self._subscribers.pop(scope_key, None)
                elif sub is not None:
                    remaining.append((scope_key, sub_id))
            if remaining:
                self._per_account[account_id] = remaining
            else:
                self._per_account.pop(account_id, None)
        _close_subscriptions(evicted)
        return len(evicted)

    def matches(self, subscription: RealtimeSubscription, event: RealtimeEvent) -> bool:
        if subscription.tenant_id != event.tenant_id or subscription.site_id != event.site_id:
            return False
        if event.kind == "notification":
            return event.recipient_account_id is not None and subscription.account_id == event.recipient_account_id
        if event.kind in {"support_chat", "support_call"}:
            if event.resident_account_id is not None and subscription.account_id == event.resident_account_id:
                if event.unit_id is None or event.unit_id in subscription.resident_unit_ids:
                    return True
            if event.staff_account_id is not None and subscription.is_support_staff and subscription.account_id == event.staff_account_id:
                return True
            if subscription.is_support_staff:
                if event.broadcast_support_site:
                    return True
                if event.supervisor_building_id is not None:
                    if subscription.is_site_support_supervisor or event.supervisor_building_id in subscription.supervisor_building_ids:
                        return True
                if event.broadcast_support_building_id is not None:
                    if subscription.is_site_support_supervisor or event.broadcast_support_building_id in subscription.support_building_ids:
                        return True
            return False
        return False

    def publish(self, event: RealtimeEvent) -> int:
        scope_key = (event.tenant_id, event.site_id)
        with self._lock:
            candidates = list(self._subscribers.get(scope_key, {}).values())
        if not candidates:
            return 0
        payload = event.to_payload()
        delivered = 0
        for subscription in candidates:
            if not self.matches(subscription, event):
                continue
            if subscription.loop.is_closed():
                continue
            subscription.loop.call_soon_threadsafe(_enqueue_latest, subscription.queue, payload)
            delivered += 1
        return delivered

    def active_count(self) -> int:
        with self._lock:
            return sum(len(bucket) for bucket in self._subscribers.values())

    def close_all(self) -> None:
        with self._lock:
            all_subs = [
                sub
                for bucket in self._subscribers.values()
                for sub in bucket.values()
            ]
            self._subscribers.clear()
            self._per_account.clear()
        _close_subscriptions(all_subs)


def resolve_broker(request: Request | None = None, session: Session | None = None) -> RealtimeEventBroker | None:
    if request is not None:
        broker = getattr(getattr(request, "app", None), "state", None)
        resolved = getattr(broker, "realtime_broker", None)
        if isinstance(resolved, RealtimeEventBroker):
            return resolved
    if session is not None:
        override = session.info.get(BROKER_OVERRIDE_KEY)
        if isinstance(override, RealtimeEventBroker):
            return override
    return None


def queue_realtime_event(
    session: Session,
    request: Request | None,
    event: RealtimeEvent,
    *,
    broker: RealtimeEventBroker | None = None,
) -> None:
    resolved = broker or resolve_broker(request, session)
    if resolved is None:
        return
    pending = session.info.setdefault(PENDING_EVENTS_KEY, [])
    pending.append((resolved, event))


def queue_realtime_disconnect(
    session: Session,
    request: Request | None,
    *,
    account_id: UUID,
    auth_session_id: UUID | None = None,
    broker: RealtimeEventBroker | None = None,
) -> None:
    resolved = broker or resolve_broker(request, session)
    if resolved is None:
        return
    pending = session.info.setdefault(PENDING_DISCONNECTS_KEY, [])
    pending.append((resolved, account_id, auth_session_id))


def _flush_pending_realtime_events(session: Session) -> None:
    disconnects = session.info.pop(PENDING_DISCONNECTS_KEY, None)
    if disconnects:
        for broker, account_id, auth_session_id in disconnects:
            try:
                if auth_session_id is not None:
                    broker.disconnect_session(account_id, auth_session_id)
                else:
                    broker.disconnect_account(account_id)
            except Exception:
                continue
    pending = session.info.pop(PENDING_EVENTS_KEY, None)
    if not pending:
        return
    for broker, event in pending:
        try:
            broker.publish(event)
        except Exception:
            continue


def _discard_pending_realtime_events(session: Session) -> None:
    session.info.pop(PENDING_EVENTS_KEY, None)
    session.info.pop(PENDING_DISCONNECTS_KEY, None)


sa_event.listen(Session, "after_commit", _flush_pending_realtime_events)
sa_event.listen(Session, "after_rollback", _discard_pending_realtime_events)
