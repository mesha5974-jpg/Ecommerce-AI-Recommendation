from django.conf import settings
from django.db import models


class ProductView(models.Model):
    """One product-page visit. This is the 'implicit feedback' the recommender learns from.

    Logged-in visitors are identified by `user`; anonymous visitors by their session key.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name="product_views"
    )
    session_key = models.CharField(max_length=40, blank=True, db_index=True)
    product = models.ForeignKey("store.Product", on_delete=models.CASCADE, related_name="views")
    viewed_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-viewed_at"]

    def __str__(self):
        who = self.user or f"session {self.session_key[:6]}"
        return f"{who} viewed {self.product}"
