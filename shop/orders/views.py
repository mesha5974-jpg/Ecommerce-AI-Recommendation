import json

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.mail import send_mail
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from store.models import Product

from .cart import Cart, CartError
from .forms import CheckoutForm
from .models import Order, OrderItem

SESSION_ORDERS_KEY = "my_orders"


def wants_json(request):
    return (
        request.headers.get("X-Requested-With") == "XMLHttpRequest"
        or "application/json" in request.headers.get("Accept", "")
    )


def _int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


# --------------------------------------------------------------------------
# Cart
# --------------------------------------------------------------------------
def cart_detail(request):
    cart = Cart(request)
    return render(request, "orders/cart.html", {"cart": cart, "items": cart.items()})


def cart_data(request):
    return JsonResponse({"ok": True, "cart": Cart(request).as_dict()})


def _cart_response(request, cart, message, ok=True, status=200, redirect_to=None):
    if wants_json(request):
        return JsonResponse({"ok": ok, "message": message, "cart": cart.as_dict()}, status=status)
    (messages.success if ok else messages.error)(request, message)
    return redirect(redirect_to or request.META.get("HTTP_REFERER") or reverse("orders:cart"))


@require_POST
def cart_add(request):
    cart = Cart(request)
    product = Product.objects.filter(pk=_int(request.POST.get("product_id"))).first()
    if product is None:
        return _cart_response(request, cart, "That product could not be found.", ok=False, status=404)
    quantity = _int(request.POST.get("quantity"), 1)
    try:
        cart.add(product, quantity, request.POST.get("size", ""), request.POST.get("color", ""))
    except CartError as exc:
        return _cart_response(request, cart, str(exc), ok=False, status=400, redirect_to=product.get_absolute_url())
    if request.POST.get("buy_now") and not wants_json(request):
        return redirect("orders:checkout")
    return _cart_response(request, cart, f"{product.name} added to your cart.", redirect_to=reverse("orders:cart"))


@require_POST
def cart_update(request):
    cart = Cart(request)
    try:
        cart.update(request.POST.get("key", ""), _int(request.POST.get("quantity"), 1))
    except CartError as exc:
        return _cart_response(request, cart, str(exc), ok=False, status=400, redirect_to=reverse("orders:cart"))
    return _cart_response(request, cart, "Cart updated.", redirect_to=reverse("orders:cart"))


@require_POST
def cart_remove(request):
    cart = Cart(request)
    cart.remove(request.POST.get("key", ""))
    return _cart_response(request, cart, "Item removed from your cart.", redirect_to=reverse("orders:cart"))


# --------------------------------------------------------------------------
# Checkout
# --------------------------------------------------------------------------
def _checkout_initial(request):
    initial = {"country": "Pakistan", "payment_method": Order.Payment.COD}
    user = request.user
    if user.is_authenticated:
        initial["full_name"] = user.get_full_name()
        initial["email"] = user.email
        last = user.orders.first()
        if last:
            initial.update(
                phone=last.phone, address=last.address, city=last.city,
                postal_code=last.postal_code, country=last.country,
            )
    return initial


def checkout(request):
    cart = Cart(request)
    if not cart.items():
        messages.info(request, "Your cart is empty. Add something beautiful first.")
        return redirect("store:shop")

    if request.method == "POST":
        form = CheckoutForm(request.POST)
        if form.is_valid():
            try:
                order = _place_order(request, cart, form)
            except CartError as exc:
                messages.error(request, str(exc))
                return redirect("orders:cart")
            return redirect("orders:success", order_number=order.order_number)
        messages.error(request, "Please correct the highlighted fields.")
    else:
        form = CheckoutForm(initial=_checkout_initial(request))

    return render(
        request,
        "orders/checkout.html",
        {"form": form, "cart": cart, "items": cart.items(), "bank_note": settings.BANK_TRANSFER_INSTRUCTIONS},
    )


@transaction.atomic
def _place_order(request, cart, form):
    # Lock the product rows and re-check stock inside the transaction.
    lines = cart.items()
    locked = {
        p.pk: p
        for p in Product.objects.select_for_update().filter(pk__in=[l["product"].pk for l in lines])
    }
    for line in lines:
        product = locked[line["product"].pk]
        if product.stock < line["quantity"]:
            raise CartError(f"Sorry, only {product.stock} of {product.name} remain. Please update your cart.")

    order = form.save(commit=False)
    order.user = request.user if request.user.is_authenticated else None
    order.subtotal = cart.subtotal
    order.shipping_cost = cart.shipping
    order.total = cart.total
    order.save()

    for line in lines:
        product = locked[line["product"].pk]
        OrderItem.objects.create(
            order=order, product=product, name=product.name, unit_price=line["unit_price"],
            quantity=line["quantity"], size=line["size"], color=line["color"],
        )
        product.stock -= line["quantity"]
        product.sales_count += line["quantity"]
        product.save(update_fields=["stock", "sales_count"])

    cart.clear()
    owned = request.session.get(SESSION_ORDERS_KEY, [])
    owned.append(order.order_number)
    request.session[SESSION_ORDERS_KEY] = owned
    _send_confirmation(order)
    return order


def _send_confirmation(order):
    lines = "\n".join(
        f"  {i.quantity} × {i.name}"
        + (f" ({', '.join(x for x in (i.size, i.color) if x)})" if i.size or i.color else "")
        + f" — {settings.CURRENCY_SYMBOL}{i.line_total:,.2f}"
        for i in order.items.all()
    )
    body = (
        f"Dear {order.full_name},\n\nThank you for your order {order.order_number}.\n\n{lines}\n\n"
        f"Subtotal: {settings.CURRENCY_SYMBOL}{order.subtotal:,.2f}\n"
        f"Shipping: {settings.CURRENCY_SYMBOL}{order.shipping_cost:,.2f}\n"
        f"Total: {settings.CURRENCY_SYMBOL}{order.total:,.2f}\n"
        f"Payment: {order.get_payment_method_display()}\n\n"
        f"Deliver to: {order.address}, {order.city} {order.postal_code}, {order.country}\n\n"
        f"With gratitude,\n{settings.STORE_NAME}"
    )
    try:
        send_mail(f"{settings.STORE_NAME} — order {order.order_number} confirmed", body, None, [order.email])
    except Exception:  # never fail an order because email failed
        pass


def _can_view(request, order):
    if request.user.is_authenticated and order.user_id == request.user.pk:
        return True
    return order.order_number in request.session.get(SESSION_ORDERS_KEY, [])


def order_success(request, order_number):
    order = get_object_or_404(Order.objects.prefetch_related("items"), order_number=order_number)
    if not _can_view(request, order):
        raise Http404
    return render(request, "orders/success.html", {"order": order, "bank_note": settings.BANK_TRANSFER_INSTRUCTIONS})


# --------------------------------------------------------------------------
# Order history (signed-in users)
# --------------------------------------------------------------------------
@login_required
def order_list(request):
    return render(request, "orders/order_list.html", {"orders": request.user.orders.prefetch_related("items")})


@login_required
def order_detail(request, order_number):
    order = get_object_or_404(Order.objects.prefetch_related("items__product"), order_number=order_number, user=request.user)
    return render(request, "orders/order_detail.html", {"order": order})


@login_required
@require_POST
@transaction.atomic
def order_cancel(request, order_number):
    order = get_object_or_404(Order, order_number=order_number, user=request.user)
    if not order.can_cancel:
        messages.error(request, "This order can no longer be cancelled.")
        return redirect(order)
    for item in order.items.select_related("product"):
        if item.product:
            item.product.stock += item.quantity
            item.product.sales_count = max(0, item.product.sales_count - item.quantity)
            item.product.save(update_fields=["stock", "sales_count"])
    order.status = Order.Status.CANCELLED
    order.save(update_fields=["status"])
    messages.success(request, f"Order {order.order_number} has been cancelled.")
    return redirect(order)
