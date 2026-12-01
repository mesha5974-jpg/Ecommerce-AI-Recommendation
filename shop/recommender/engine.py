"""
Hybrid recommendation engine for the Aurelia store.

Three ideas are combined:

1. CONTENT-BASED   TF-IDF over each product's text (name, brand, category, description,
                   colours, specs) + a small price-closeness bonus. Cosine similarity
                   tells us "these two products look alike".
2. COLLABORATIVE   Item-based filtering. Shoppers (users or anonymous sessions) are rows,
                   products are columns, and the cell holds how strongly the shopper
                   interacted (order > wishlist/good review > view). Cosine similarity
                   between product columns tells us "people who liked A also liked B".
                   A shrinkage term damps similarities backed by very few shoppers.
3. HYBRID          Both similarity matrices are row-normalised and blended:
                       H = alpha * content + (1 - alpha) * collaborative
                   Products with no collaborative data yet (cold start) use content only.
                   If a visitor has no history at all, popularity is used.

Everything is plain numpy / scikit-learn; no GPU or external service is needed.
"""
import threading
import time
from collections import defaultdict

import numpy as np
from django.conf import settings
from scipy.sparse import csr_matrix
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

# How much each kind of behaviour says about interest.
SIGNAL_WEIGHTS = {"order": 5.0, "wishlist": 3.0, "review": 3.0, "view": 1.0}
MIN_GOOD_RATING = 4          # reviews below this are not treated as a "like"
PRICE_SHARE = 0.15           # share of the content score that comes from price closeness
SHRINKAGE = 2.0              # co = co / (co + SHRINKAGE) for collaborative similarity
EPS = 1e-9


def _setting(name, default):
    return getattr(settings, name, default)


# ---------------------------------------------------------------------------
# Loading behaviour data
# ---------------------------------------------------------------------------
def _put(data, actor, product_id, weight):
    if product_id is None:
        return
    cur = data[actor].get(product_id, 0.0)
    data[actor][product_id] = max(cur, weight)  # strongest signal wins, repeats don't pile up


def load_interactions():
    """Return {actor: {product_id: weight}} built from orders, wishlists, reviews and views."""
    from orders.models import OrderItem
    from store.models import Review, WishlistItem

    from .models import ProductView

    data = defaultdict(dict)

    items = OrderItem.objects.exclude(order__status="cancelled").filter(order__user__isnull=False)
    for user_id, product_id in items.values_list("order__user_id", "product_id"):
        _put(data, f"u{user_id}", product_id, SIGNAL_WEIGHTS["order"])

    for user_id, product_id in WishlistItem.objects.values_list("user_id", "product_id"):
        _put(data, f"u{user_id}", product_id, SIGNAL_WEIGHTS["wishlist"])

    good = Review.objects.filter(user__isnull=False, rating__gte=MIN_GOOD_RATING)
    for user_id, product_id in good.values_list("user_id", "product_id"):
        _put(data, f"u{user_id}", product_id, SIGNAL_WEIGHTS["review"])

    for user_id, session_key, product_id in ProductView.objects.values_list("user_id", "session_key", "product_id"):
        actor = f"u{user_id}" if user_id else f"s{session_key}"
        _put(data, actor, product_id, SIGNAL_WEIGHTS["view"])

    return dict(data)


def actor_key(request):
    if request.user.is_authenticated:
        return f"u{request.user.pk}"
    key = request.session.session_key
    return f"s{key}" if key else None


def history_for_actor(actor):
    """Cheaper than load_interactions() when we only need one shopper."""
    from orders.models import OrderItem
    from store.models import Review, WishlistItem

    from .models import ProductView

    if not actor:
        return {}
    out = defaultdict(dict)
    if actor.startswith("u"):
        uid = int(actor[1:])
        for (pid,) in OrderItem.objects.exclude(order__status="cancelled").filter(order__user_id=uid).values_list("product_id"):
            _put(out, actor, pid, SIGNAL_WEIGHTS["order"])
        for (pid,) in WishlistItem.objects.filter(user_id=uid).values_list("product_id"):
            _put(out, actor, pid, SIGNAL_WEIGHTS["wishlist"])
        for (pid,) in Review.objects.filter(user_id=uid, rating__gte=MIN_GOOD_RATING).values_list("product_id"):
            _put(out, actor, pid, SIGNAL_WEIGHTS["review"])
        views = ProductView.objects.filter(user_id=uid)
    else:
        views = ProductView.objects.filter(session_key=actor[1:], user__isnull=True)
    for (pid,) in views.values_list("product_id"):
        _put(out, actor, pid, SIGNAL_WEIGHTS["view"])
    return dict(out.get(actor, {}))


# ---------------------------------------------------------------------------
# The model
# ---------------------------------------------------------------------------
class Recommender:
    def __init__(self, interactions=None, alpha=None):
        from store.models import Product

        self.alpha = _setting("RECOMMENDER_ALPHA", 0.6) if alpha is None else alpha
        self.products = list(Product.objects.select_related("category", "brand"))
        self.ids = [p.pk for p in self.products]
        self.pos = {pid: i for i, pid in enumerate(self.ids)}
        self.n = len(self.ids)
        self.in_stock = np.array([p.stock > 0 for p in self.products], dtype=bool)  # dtype matters when the shop is empty
        self.interactions = load_interactions() if interactions is None else interactions
        self.content = self._build_content()
        self.collab = self._build_collaborative()
        self.popularity = self._build_popularity()
        self._hybrid_cache = {}
        self.built_at = time.time()

    # -- content-based ------------------------------------------------------
    def _build_content(self):
        if self.n == 0:
            return np.zeros((0, 0), dtype=np.float32)
        docs = []
        for p in self.products:
            specs = " ".join(str(v) for v in p.specs.values()) if isinstance(p.specs, dict) else ""
            # Repeating category/brand makes them count for more than a stray word in the description.
            docs.append(" ".join([
                p.name, p.brand.name, p.brand.name, p.category.name, p.category.name, p.category.name,
                p.short_description, p.description, p.colors or "", specs,
            ]))
        tfidf = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True, min_df=1)
        text_sim = cosine_similarity(tfidf.fit_transform(docs)).astype(np.float32)

        log_price = np.log1p(np.array([float(p.effective_price) for p in self.products]))
        spread = max(log_price.max() - log_price.min(), EPS)
        price_sim = 1.0 - np.abs(log_price[:, None] - log_price[None, :]) / spread

        sim = (1 - PRICE_SHARE) * text_sim + PRICE_SHARE * price_sim.astype(np.float32)
        np.fill_diagonal(sim, 0.0)
        return sim

    # -- collaborative (item-item) -------------------------------------------
    def _build_collaborative(self):
        sim = np.zeros((self.n, self.n), dtype=np.float32)
        rows, cols, vals = [], [], []
        for r, (_, history) in enumerate(self.interactions.items()):
            for pid, w in history.items():
                if pid in self.pos:
                    rows.append(r), cols.append(self.pos[pid]), vals.append(w)
        if not vals:
            return sim
        m = csr_matrix((vals, (rows, cols)), shape=(len(self.interactions), self.n))
        sim = cosine_similarity(m.T).astype(np.float32)
        binary = (m > 0).astype(np.float32)
        co = (binary.T @ binary).toarray()               # how many shoppers touched both items
        sim *= co / (co + SHRINKAGE)                     # distrust pairs seen together only once or twice
        np.fill_diagonal(sim, 0.0)
        return sim

    def _build_popularity(self):
        if self.n == 0:
            return np.zeros(0)
        sales = np.array([p.sales_count for p in self.products], dtype=float)
        rating = np.array([float(p.rating_avg) for p in self.products])
        counts = np.zeros(self.n)
        for history in self.interactions.values():
            for pid in history:
                if pid in self.pos:
                    counts[self.pos[pid]] += 1
        score = 0.4 * (sales / (sales.max() or 1)) + 0.4 * (counts / (counts.max() or 1)) + 0.2 * (rating / 5.0)
        return score

    # -- hybrid ---------------------------------------------------------------
    def hybrid(self, alpha=None):
        if self.n == 0:  # empty catalogue: nothing to blend
            return self.content
        alpha = self.alpha if alpha is None else alpha
        key = round(alpha, 4)
        if key not in self._hybrid_cache:
            c = self.content / (self.content.max(axis=1, keepdims=True) + EPS)
            cf = self.collab / (self.collab.max(axis=1, keepdims=True) + EPS)
            has_cf = (self.collab.max(axis=1) > 0)[:, None]
            blended = alpha * c + (1 - alpha) * cf
            # Cold start: an item nobody has interacted with yet falls back to content similarity.
            self._hybrid_cache[key] = np.where(has_cf, blended, c) if alpha < 1 else c
        return self._hybrid_cache[key]

    # -- queries ----------------------------------------------------------------
    def _top(self, scores, n, exclude_ids):
        scores = scores.astype(float).copy()
        scores[~self.in_stock] = -np.inf
        for pid in exclude_ids:
            if pid in self.pos:
                scores[self.pos[pid]] = -np.inf
        order = np.argsort(-scores, kind="stable")
        return [(self.ids[i], float(scores[i])) for i in order if np.isfinite(scores[i])][:n]

    def popular(self, n=4, exclude_ids=()):
        return self._top(self.popularity, n, exclude_ids)

    def similar(self, product_id, n=4, alpha=None, exclude_ids=()):
        """'You may also like' for one product."""
        if product_id not in self.pos:
            return []
        scores = self.hybrid(alpha)[self.pos[product_id]].copy()
        scores[self.pos[product_id]] = -np.inf
        return self._top(scores, n, exclude_ids)

    def for_history(self, history, n=4, alpha=None, exclude_ids=()):
        """Personalised picks from a {product_id: weight} history; tops up with popular items."""
        history = {pid: w for pid, w in history.items() if pid in self.pos}
        if not history:
            return self.popular(n, exclude_ids)
        sim = self.hybrid(alpha)
        weights = np.zeros(self.n)
        for pid, w in history.items():
            weights[self.pos[pid]] = w
        scores = (weights @ sim) / weights.sum()
        skip = set(exclude_ids) | set(history)  # never recommend what they already bought, saved or viewed
        picks = self._top(scores, n, skip)
        picks = [(pid, s) for pid, s in picks if s > 0]
        if len(picks) < n:  # not enough signal: pad with popular items
            have = {pid for pid, _ in picks}
            picks += self.popular(n - len(picks), skip | have)
        return picks


# ---------------------------------------------------------------------------
# Cached singleton + helpers used by the template tags
# ---------------------------------------------------------------------------
_lock = threading.Lock()
_instance = None


def get_recommender(force=False):
    """The model is rebuilt at most every RECOMMENDER_CACHE_SECONDS (default 300)."""
    global _instance
    ttl = _setting("RECOMMENDER_CACHE_SECONDS", 300)
    with _lock:
        if force or _instance is None or time.time() - _instance.built_at > ttl:
            _instance = Recommender()
        return _instance


def _load_products(ids):
    from store.models import Product

    found = Product.objects.filter(pk__in=ids, stock__gt=0).select_related("category", "brand").prefetch_related("images")
    by_id = {p.pk: p for p in found}
    return [by_id[i] for i in ids if i in by_id]


def similar_products(product, n=4):
    rec = get_recommender()
    return _load_products([pid for pid, _ in rec.similar(product.pk, n)])


def recommended_for_request(request, n=4, exclude_ids=()):
    rec = get_recommender()
    history = history_for_actor(actor_key(request))
    return _load_products([pid for pid, _ in rec.for_history(history, n, exclude_ids=exclude_ids)])
