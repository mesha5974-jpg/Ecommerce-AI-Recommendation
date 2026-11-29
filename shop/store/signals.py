from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver

from . import wishlist


@receiver(user_logged_in)
def merge_guest_wishlist(sender, request, user, **kwargs):
    if request is not None and hasattr(request, "session"):
        wishlist.merge_session_into_user(request, user)
