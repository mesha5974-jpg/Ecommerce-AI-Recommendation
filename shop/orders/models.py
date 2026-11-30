import secrets
import string

from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from django.urls import reverse

from store.models import Product

_ALPHABET = string.ascii_uppercase + string.digits


def generate_order_number():
    while True:
        number = "AUR-" + "".join(secrets.choice(_ALPHABET) for _ in range(8))
        if not Order.objects.filter(order_number=number).exists():
            return number


phone_validator = RegexValidator(
    regex=r"^\+?[0-9][0-9\s\-()]{6,18}$",
    message="Enter a valid phone number (digits, spaces, dashes; optional leading +).",
)


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        CONFIRMED = "confirmed", "Confirmed"
        SHIPPED = "shipped", "Shipped"
        DELIVERED = "delivered", "Delivered"
        CANCELLED = "cancelled", "Cancelled"

    class Payment(models.TextChoices):
        COD = "cod", "Cash on Delivery"
        BANK = "bank", "Bank Transfer"

    order_number = models.CharField(max_length=20, unique=True, default=generate_order_number, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="orders")
    full_name = models.CharField(max_length=120)
    email = models.EmailField()
    phone = models.CharField(max_length=24, validators=[phone_validator])
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=80)
    postal_code = models.CharField(max_length=16)
    country = models.CharField(max_length=80, default="Pakistan")
    notes = models.TextField(max_length=500, blank=True)
    payment_method = models.CharField(max_length=10, choices=Payment.choices, default=Payment.COD)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    subtotal = models.DecimalField(max_digits=12, decimal_places=2)
    shipping_cost = models.DecimalField(max_digits=10, decimal_places=2)
    total = models.DecimalField(max_digits=12, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.order_number

    def get_absolute_url(self):
        return reverse("orders:detail", args=[self.order_number])

    @property
    def can_cancel(self):
        return self.status == self.Status.PENDING


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, null=True, on_delete=models.SET_NULL, related_name="order_items")
    name = models.CharField(max_length=160)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField()
    size = models.CharField(max_length=30, blank=True)
    color = models.CharField(max_length=30, blank=True)

    def __str__(self):
        return f"{self.quantity} × {self.name}"

    @property
    def line_total(self):
        return self.unit_price * self.quantity
