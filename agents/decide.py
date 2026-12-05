"""The owner's decisions on a delivery: approve (SEO goes to the site), ask for changes, skip, undo."""
from django.db import transaction
from django.utils import timezone

from . import notify, runner
from .models import Delivery


class DecisionError(Exception):
    pass


def _lock(pk):
    return Delivery.objects.select_for_update().get(pk=pk)


def approve(delivery, user=""):
    with transaction.atomic():
        d = _lock(delivery.pk)
        if not d.is_pending:
            raise DecisionError(f"Essa entrega já foi decidida ({d.get_status_display().lower()}).")
        if d.kind == Delivery.Kind.SEO_EXPERIENCE:
            exp = d.experience
            if not exp:
                raise DecisionError("O passeio dessa entrega não existe mais.")
            fields = d.data.get("fields") or {}
            d.data["before"] = {k: getattr(exp, k) or "" for k in fields}
            for k, v in fields.items():
                setattr(exp, k, v)
            exp.save(update_fields=list(fields) + ["updated_at"])
            d.applied_at = timezone.now()
        d.status, d.decided_at, d.decided_by = Delivery.Status.APPROVED, timezone.now(), user
        d.save()
    notify.decided(d)
    return d


def skip(delivery, user=""):
    with transaction.atomic():
        d = _lock(delivery.pk)
        if not d.is_pending:
            raise DecisionError(f"Essa entrega já foi decidida ({d.get_status_display().lower()}).")
        d.status, d.decided_at, d.decided_by = Delivery.Status.SKIPPED, timezone.now(), user
        d.save(update_fields=["status", "decided_at", "decided_by"])
    notify.decided(d)
    return d


def ask_changes(delivery, feedback, user=""):
    feedback = (feedback or "").strip()
    if not feedback:
        raise DecisionError("Escreva o que precisa mudar.")
    with transaction.atomic():
        d = _lock(delivery.pk)
        if not d.is_pending:
            raise DecisionError(f"Essa entrega já foi decidida ({d.get_status_display().lower()}).")
        d.status, d.feedback = Delivery.Status.CHANGES, feedback[:2000]
        d.decided_at, d.decided_by = timezone.now(), user
        d.save(update_fields=["status", "feedback", "decided_at", "decided_by"])
        task = runner.Task.objects.create(agent=d.agent, request=feedback, created_by=user, revision_of=d)
    notify.decided(d)
    runner.start(task)
    return task


def undo(delivery, user=""):
    """Put back the SEO texts the approval replaced (only if nobody edited them since)."""
    with transaction.atomic():
        d = _lock(delivery.pk)
        if d.status != Delivery.Status.APPROVED or d.kind != Delivery.Kind.SEO_EXPERIENCE or not d.applied_at:
            raise DecisionError("Só dá para desfazer textos de SEO aprovados.")
        exp = d.experience
        if not exp:
            raise DecisionError("O passeio dessa entrega não existe mais.")
        fields, before = d.data.get("fields") or {}, d.data.get("before") or {}
        changed = [k for k, v in fields.items() if (getattr(exp, k) or "") != v]
        if changed:
            raise DecisionError("Esses textos foram editados depois da aprovação; desfaça manualmente no passeio.")
        for k in fields:
            setattr(exp, k, before.get(k, ""))
        exp.save(update_fields=list(fields) + ["updated_at"])
        d.status, d.decided_by = Delivery.Status.UNDONE, user
        d.save(update_fields=["status", "decided_by"])
    return d
