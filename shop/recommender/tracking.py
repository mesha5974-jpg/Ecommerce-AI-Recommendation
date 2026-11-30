"""Records product views (call `record_view` from the product detail view)."""
from datetime import timedelta

from django.utils import timezone

from .models import ProductView

DEDUP_WINDOW = timedelta(minutes=30)  # refreshing the page must not inflate the signal


def actor_for(request):
    """Return ('user', id) or ('session', key) describing who is browsing."""
    if request.user.is_authenticated:
        return "user", request.user.pk
    if not request.session.session_key:
        request.session.create()
    return "session", request.session.session_key


def record_view(request, product):
    kind, ident = actor_for(request)
    recent = ProductView.objects.filter(product=product, viewed_at__gte=timezone.now() - DEDUP_WINDOW)
    recent = recent.filter(user_id=ident) if kind == "user" else recent.filter(session_key=ident, user__isnull=True)
    if recent.exists():
        return
    ProductView.objects.create(
        product=product,
        user=request.user if kind == "user" else None,
        session_key=request.session.session_key or "",
    )
