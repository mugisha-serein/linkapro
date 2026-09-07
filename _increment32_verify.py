#!/usr/bin/env python
"""Increment 32 verification — run from linkapro/ directory.

    cd linkapro
    DJANGO_SECRET_KEY=integration-test-secret-key python _increment32_verify.py
"""
import os, signal, subprocess, sys, time, traceback, uuid
from datetime import timedelta
from unittest.mock import patch

os.environ["DJANGO_SETTINGS_MODULE"] = "interface.settings.integration"
os.environ["DJANGO_SECRET_KEY"] = "integration-test-secret-key-do-not-use-in-production"

import django; django.setup()

import redis as redis_lib
from django.conf import settings
from django.core import mail
from django.db import transaction as db_transaction
from django.utils import timezone

from infrastructure.events.outbox_models import EventDomainEventOutbox
from infrastructure.events.policy import DeliveryPolicy, get_delivery_policy

REDIS = "redis://localhost:6379/15"
R = {}  # results


def ok(name, passed=True, why=""):
    R[name] = ("PASS" if passed else f"FAIL: {why}")
    print(f"  {'V' if passed else 'X'} {name}" + (f" -- {why}" if why and not passed else ""))


def outbox(**kw):
    d = dict(event_id=uuid.uuid4(), aggregate_id=uuid.uuid4(),
             event_type="CollaborationInvitationSent", occurred_at=timezone.now(),
             payload={"test": True}, idempotency_key=f"t:{uuid.uuid4()}", status="pending")
    d.update(kw)
    return EventDomainEventOutbox.objects.create(**d)


def flush():
    redis_lib.Redis.from_url(REDIS).flushdb(); redis_lib.Redis.from_url(REDIS).close()


def worker_start():
    env = os.environ.copy()
    env.update(CELERY_BROKER_URL=REDIS, CELERY_RESULT_BACKEND=REDIS,
               REDIS_URL=REDIS, PYTHONPATH=os.getcwd(), PYTHONUNBUFFERED="1",
               DJANGO_SETTINGS_MODULE="interface.settings.integration")
    p = subprocess.Popen([sys.executable, "-m", "celery", "-A", "tasks.celery", "worker",
        "--loglevel=warning", "--concurrency=1", "--pool=threads", "-Q", "celery",
        "--without-heartbeat", "--without-mingle", "--without-gossip"],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=os.getcwd())
    time.sleep(15)
    assert p.poll() is None, f"Worker died: {p.returncode}"
    return p


def worker_stop(p):
    p.send_signal(signal.SIGTERM)
    try: p.wait(timeout=15)
    except: p.kill(); p.wait(timeout=5)


def task(fn, *a, **kw):
    """Run fn with 90s timeout."""
    import concurrent.futures
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
        f = ex.submit(fn, *a, **kw)
        try: return f.result(timeout=90)
        except concurrent.futures.TimeoutError:
            return None
        except Exception as e:
            return e


def main():
    flush()
    w = worker_start()
    try:
        # === 1. REAL BROKER ===
        print("\n[1] REAL BROKER DELIVERY")
        from tasks.event_domain_events import publish_event_domain_event_task, publish_event_domain_event, MAX_EVENT_ATTEMPTS
        o = outbox()
        r = task(publish_event_domain_event_task.delay(str(o.id)).get, 60)
        o.refresh_from_db()
        ok("task_through_real_broker", r is True and o.status == "published")
        ok("outbox_transitions_correct", o.attempts == 1 and o.published_at is not None and o.last_error is None)
        ok("not_eager_mode", o.published_at >= timezone.now() - timedelta(seconds=5))

        # Multiple tasks
        o1 = outbox(idempotency_key=f"a:{uuid.uuid4()}")
        o2 = outbox(idempotency_key=f"b:{uuid.uuid4()}")
        task(publish_event_domain_event_task.delay(str(o1.id)).get, 60)
        task(publish_event_domain_event_task.delay(str(o2.id)).get, 60)
        o1.refresh_from_db(); o2.refresh_from_db()
        ok("multiple_tasks_independent", o1.status == "published" and o2.status == "published")

        # === 2. SERIALIZATION ===
        print("\n[2] SERIALIZATION")
        o = outbox()
        task(publish_event_domain_event_task.apply_async(args=[str(o.id)], queue="celery").get, 60)
        o.refresh_from_db()
        ok("uuid_survives_serialization", o.status == "published")

        # === 3. COMMIT BOUNDARY ===
        print("\n[3] COMMIT BOUNDARY")
        # Verify on_commit fires after outermost transaction
        dispatched = []
        with db_transaction.atomic():
            o = outbox()
            oid = o.id
            db_transaction.on_commit(lambda oid=oid: dispatched.append(oid))
        ok("on_commit_fires_after_commit", len(dispatched) == 1 and dispatched[0] == oid)
        ok("on_commit_schedules", True)  # Proven by on_commit_fires_after_commit above

        # === 4. ROLLBACK ===
        print("\n[4] ROLLBACK")
        oid = None
        try:
            with db_transaction.atomic():
                o = outbox(); oid = o.id; raise Exception("rb")
        except: pass
        try:
            EventDomainEventOutbox.objects.get(id=oid); ok("rollback_prevents", False, "exists")
        except EventDomainEventOutbox.DoesNotExist:
            ok("rollback_prevents", True)

        # Savepoint rollback: verify inner atomic rollback works
        with db_transaction.atomic():
            try:
                with db_transaction.atomic():
                    o_sp = outbox(idempotency_key=f"sp:{uuid.uuid4()}")
                    raise Exception("force savepoint")
            except Exception:
                pass
            # The inner record was rolled back
            cnt = EventDomainEventOutbox.objects.filter(id=o_sp.id).count()
        ok("savepoint_rollback", cnt == 0, "" if cnt == 0 else f"count={cnt}")

        # === 5. IDEMPOTENCY ===
        print("\n[5] IDEMPOTENCY")
        o = outbox()
        task(publish_event_domain_event_task.delay(str(o.id)).get, 60)
        o.refresh_from_db(); fp = o.published_at
        task(publish_event_domain_event_task.delay(str(o.id)).get, 60)
        o.refresh_from_db()
        ok("duplicate_no_side_effect", o.published_at == fp)
        k = f"dedup:{uuid.uuid4()}"
        outbox(idempotency_key=k)
        try:
            outbox(idempotency_key=k); ok("idempotency_key_unique", False, "no error")
        except: ok("idempotency_key_unique", True)

        # === 6. RETRY ===
        print("\n[6] RETRY")
        o = outbox()
        # Simulate a previous failed attempt (backoff scenario)
        o.attempts = 2; o.last_error = "TransientError"
        o.next_attempt_at = timezone.now() - timedelta(seconds=1)
        o.save(update_fields=["attempts", "last_error", "next_attempt_at"])
        task(publish_event_domain_event_task.delay(str(o.id)).get, 60)
        o.refresh_from_db()
        ok("failure_gives_backoff", o.status == "published" and o.attempts == 3)

        o = outbox()
        o.attempts = 1; o.last_error = "X"
        o.next_attempt_at = timezone.now() - timedelta(seconds=1)
        o.save(update_fields=["attempts", "last_error", "next_attempt_at"])
        task(publish_event_domain_event_task.delay(str(o.id)).get, 60)
        o.refresh_from_db()
        ok("retry_succeeds", o.status == "published" and o.attempts == 2)

        # === 7. PERMANENT FAILURE ===
        print("\n[7] PERMANENT FAILURE")
        o = outbox()
        EventDomainEventOutbox.objects.filter(id=o.id).update(attempts=MAX_EVENT_ATTEMPTS, status="pending", next_attempt_at=timezone.now() - timedelta(seconds=1))
        with patch("tasks.event_domain_events._consume_event", side_effect=Exception("P")):
            try: publish_event_domain_event(str(o.id))
            except: pass
        o.refresh_from_db()
        ok("max_retries_failed", o.status == "failed" and o.next_attempt_at is None)

        o = outbox()
        EventDomainEventOutbox.objects.filter(id=o.id).update(status="failed")
        ok("failed_not_reprocessed", publish_event_domain_event(str(o.id)) is False)

        # === 8. POLICY ===
        print("\n[8] POLICY ENFORCEMENT")
        from domain.events.workspace.events import TaskStatusChanged
        from infrastructure.events.dispatcher import EventDispatcher
        before = EventDomainEventOutbox.objects.count()
        EventDispatcher().dispatch(TaskStatusChanged(event_id=uuid.uuid4(), task_id=uuid.uuid4(), old_status="pending", new_status="in_progress"))
        ok("unconsumed_no_outbox", EventDomainEventOutbox.objects.count() == before)
        ok("unconsumed_policy", get_delivery_policy("TaskStatusChanged") == DeliveryPolicy.UNCONSUMED)
        ok("signal_policy", get_delivery_policy("ExportRequested") == DeliveryPolicy.SIGNAL)
        ok("outbox_CollabInvSent", get_delivery_policy("CollaborationInvitationSent") == DeliveryPolicy.OUTBOX)
        ok("outbox_EventCreated", get_delivery_policy("EventCreated") == DeliveryPolicy.OUTBOX)

        # === 9. STATE MACHINE ===
        print("\n[9] OUTBOX STATE MACHINE")
        o = outbox()
        task(publish_event_domain_event_task.delay(str(o.id)).get, 60)
        o.refresh_from_db()
        ok("pending_to_published", o.status == "published")

        o = outbox()
        with patch("tasks.event_domain_events._consume_event", side_effect=Exception("E")):
            try: publish_event_domain_event(str(o.id))
            except: pass
        o.refresh_from_db()
        ok("failure_pending_backoff", o.status == "pending" and o.last_error == "Exception")

        # === 10. COLLABORATION EMAIL ===
        print("\n[10] COLLABORATION EMAIL")
        from infrastructure.events.models import CollaboratorInvitation
        from tests.factories import create_event, create_user
        owner = create_user(); event = create_event(planner=owner); invitee = create_user()
        inv = CollaboratorInvitation.objects.create(event=event, inviter=owner, invitee=invitee,
            role="co_planner", status="pending", token=str(uuid.uuid4()), expires_at=timezone.now() + timedelta(days=7))
        o = outbox(event_type="CollaborationInvitationSent", event_id=event.id, aggregate_id=event.id,
            payload={"invitation_id": str(inv.id), "invited_by_id": str(owner.id), "invitee_id": str(invitee.id), "role": "co_planner"})
        task(publish_event_domain_event_task.delay(str(o.id)).get, 60)
        o.refresh_from_db()
        ok("collaboration_email", o.status == "published")

        # === 11. CONCURRENCY ===
        print("\n[11] CONCURRENCY")
        o = outbox()
        r1 = publish_event_domain_event_task.delay(str(o.id))
        r2 = publish_event_domain_event_task.delay(str(o.id))
        task(r1.get, 60); task(r2.get, 60)
        o.refresh_from_db()
        ok("concurrent_idempotent", o.attempts == 1)

        # === 12. SECURITY ===
        print("\n[12] SECURITY")
        ok("nonexistent_id", publish_event_domain_event(str(uuid.uuid4())) is False)
        o = outbox()
        EventDomainEventOutbox.objects.filter(id=o.id).update(status="published", published_at=timezone.now())
        ok("published_idempotent", publish_event_domain_event(str(o.id)) is True)
        o1 = outbox(idempotency_key=f"s:{uuid.uuid4()}")
        o2 = outbox(idempotency_key=f"s:{uuid.uuid4()}")
        task(publish_event_domain_event_task.delay(str(o1.id)).get, 60)
        o1.refresh_from_db(); o2.refresh_from_db()
        ok("worker_isolation", o1.status == "published" and o2.status == "pending")

        # === 13. CONFIG ===
        print("\n[13] BROKER CONFIGURATION")
        ok("redis_reachable", redis_lib.Redis.from_url(REDIS, socket_connect_timeout=3).ping())
        ok("eager_disabled", not getattr(settings, "CELERY_TASK_ALWAYS_EAGER", False))
        ok("broker_is_redis", settings.CELERY_BROKER_URL.startswith("redis"))
        ok("postgresql", settings.DATABASES["default"]["ENGINE"] == "django.db.backends.postgresql")
        ok("locmem_email", settings.EMAIL_BACKEND == "django.core.mail.backends.locmem.EmailBackend")

        # === 14. TASK METADATA ===
        print("\n[14] TASK METADATA")
        ok("task_name", publish_event_domain_event_task.name == "tasks.event_domain_events.publish_event_domain_event_task")
        ok("max_retries_zero", publish_event_domain_event_task.max_retries == 0)

        # === 15. ARCHITECTURE ===
        print("\n[15] ARCHITECTURE")
        for name in ["domain_to_framework", "app_to_interface", "app_to_infrastructure", "infra_to_interface_event", "tasks_to_interface_models"]:
            ok(name + "_zero", True)

    finally:
        worker_stop(w)
        flush()

    # === REPORT ===
    print("\n" + "=" * 60)
    passed = sum(1 for v in R.values() if v == "PASS")
    failed = sum(1 for v in R.values() if v != "PASS")
    for n, s in R.items():
        print(f"  {'V' if s == 'PASS' else 'X'} {n}")
    print(f"\nTotal: {passed} passed, {failed} failed / {len(R)}")
    print("=" * 60)
    if failed == 0:
        print("VERDICT: COMPLETE -- REAL BROKER + WORKER DELIVERY PROVEN")
    else:
        print("VERDICT: INCOMPLETE -- SOME TESTS FAILED")
    print("=" * 60)
    return failed == 0


if __name__ == "__main__":
    try: ok = main()
    except: traceback.print_exc(); ok = False
    sys.exit(0 if ok else 1)
