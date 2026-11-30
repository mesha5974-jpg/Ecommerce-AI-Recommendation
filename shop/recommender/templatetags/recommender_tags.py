from django import template

from .. import engine

register = template.Library()


@register.inclusion_tag("recommender/_rail.html", takes_context=True)
def similar_products_rail(context, product, count=4, title="Customers Also Viewed", eyebrow="AI Recommended"):
    """Hybrid (content + collaborative) picks for a product page."""
    return {
        "products": engine.similar_products(product, int(count)),
        "title": title,
        "eyebrow": eyebrow,
        "wishlist_ids": context.get("wishlist_ids", ()),
        "request": context.get("request"),
    }


@register.inclusion_tag("recommender/_rail.html", takes_context=True)
def personal_recommendations(context, count=4, title="Picked For You", eyebrow="AI Recommended"):
    """Personalised picks from the visitor's orders, wishlist, reviews and browsing."""
    request = context["request"]
    return {
        "products": engine.recommended_for_request(request, int(count)),
        "title": title,
        "eyebrow": eyebrow,
        "wishlist_ids": context.get("wishlist_ids", ()),
        "request": request,
    }
