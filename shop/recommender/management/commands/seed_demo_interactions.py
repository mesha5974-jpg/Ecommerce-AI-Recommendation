"""Create SYNTHETIC shoppers so the collaborative filter has something to learn from.

    python manage.py seed_demo_interactions            # 80 demo shoppers
    python manage.py seed_demo_interactions --clear    # remove all demo data again

Demo accounts are named demo_shopper_N and their orders carry the note "DEMO DATA".
Use only for development / demonstrating the system; report real numbers from real data.
"""
import random
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from orders.models import Order, OrderItem
from recommender.models import ProductView
from store.models import Category, Product, WishlistItem

PREFIX = "demo_shopper_"
NOTE = "DEMO DATA"

# Taste groups: shoppers mostly browse/buy inside one group, with a little crossover.
PERSONAS = [
    ["mens-fashion", "shoes-sneakers", "luxury-watches"],
    ["womens-fashion", "jewelry", "bags-wallets"],
    ["smart-watches", "sunglasses", "premium-accessories"],
]


class Command(BaseCommand):
    help = "Generate (or --clear) synthetic demo shoppers, orders, wishlists and views."

    def add_arguments(self, parser):
        parser.add_argument("--users", type=int, default=80)
        parser.add_argument("--seed", type=int, default=42)
        parser.add_argument("--clear", action="store_true")

    @transaction.atomic
    def handle(self, *args, **opts):
        User = get_user_model()
        Order.objects.filter(notes=NOTE).delete()
        User.objects.filter(username__startswith=PREFIX).delete()
        if opts["clear"]:
            self.stdout.write(self.style.SUCCESS("Demo data removed."))
            return

        rng = random.Random(opts["seed"])
        cats = {c.slug: list(Product.objects.filter(category=c, stock__gt=0)) for c in Category.objects.all()}
        everything = [p for ps in cats.values() for p in ps]
        if not everything:
            self.stderr.write("No products found. Run seed_store first.")
            return

        orders = views = wishes = 0
        for i in range(1, opts["users"] + 1):
            user = User.objects.create_user(f"{PREFIX}{i}", f"{PREFIX}{i}@example.com")
            user.set_unusable_password()
            user.save()
            persona = rng.choice(PERSONAS)
            pool = [p for slug in persona for p in cats.get(slug, [])]
            if not pool:
                pool = everything

            def pick(k):
                # 85% from the shopper's taste group, 15% random crossover.
                out = set()
                while len(out) < k:
                    out.add(rng.choice(pool if rng.random() < 0.85 else everything))
                return list(out)

            bought = pick(rng.randint(2, 4))
            order = Order.objects.create(
                user=user, full_name=user.username, email=user.email, phone="+920000000000",
                address="Demo address", city="Bahawalpur", postal_code="63100", notes=NOTE,
                status=Order.Status.DELIVERED, subtotal=Decimal("0"), shipping_cost=Decimal("0"), total=Decimal("0"),
            )
            total = Decimal("0")
            for p in bought:
                OrderItem.objects.create(order=order, product=p, name=p.name, unit_price=p.effective_price, quantity=1)
                total += p.effective_price
            order.subtotal = order.total = total
            order.save()
            orders += 1

            for p in pick(rng.randint(0, 2)):
                _, created = WishlistItem.objects.get_or_create(user=user, product=p)
                wishes += created
            for p in set(bought) | set(pick(rng.randint(3, 6))):
                ProductView.objects.create(user=user, product=p)
                views += 1

        self.stdout.write(self.style.SUCCESS(
            f"Created {opts['users']} demo shoppers, {orders} orders, {wishes} wishlist items, {views} views."))
