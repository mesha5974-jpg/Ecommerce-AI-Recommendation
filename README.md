# Aurelia — AI-Based E-commerce Recommendation System

A luxury e-commerce web store built with **Django**, extended with a **hybrid AI recommender**
(content-based + collaborative filtering) that suggests products to shoppers.

Final-year project — Department of Information Technology, Islamia University of Bahawalpur.

---

## Features

**Storefront**
- Home page with hero, categories, best sellers, new arrivals, collections and testimonials
- Shop page with category/brand/price filters, sale filter, sorting and pagination
- Product pages: image gallery, sizes/colors, specs, stock, reviews and rating breakdown
- Session-based shopping cart with a slide-out cart drawer
- Wishlist (works for guests and merges into the account on login)
- Checkout with Cash on Delivery or Bank Transfer, order confirmation email, order history and cancellation
- User accounts: register, login, profile
- Static pages (About, Contact, FAQ, Privacy, Terms), newsletter signup, custom 404/500 pages
- Django admin for products, categories, brands, collections, orders and reviews

**AI recommender** (`recommender/` app)
- **Content-based filtering** — TF-IDF on product text plus a price-closeness bonus, compared with cosine similarity
- **Collaborative filtering** — item-based, learned from orders (weight 5), wishlists (3), good reviews (3) and product views (1)
- **Hybrid score** — `alpha × content + (1 − alpha) × collaborative`; products with no behaviour data fall back to content only
- **Cold start** — brand-new visitors get popular products
- **"Customers Also Viewed"** row on every product page and **"Picked For You"** row on the home page
- **Offline evaluation** command reporting Hit-Rate@K, Precision@K, MRR and coverage

## Tech stack

| Layer | Technology |
|---|---|
| Backend | Python 3, Django 5/6 |
| Frontend | Django templates, HTML, CSS, vanilla JavaScript |
| Database | SQLite (default) |
| AI / ML | scikit-learn (TF-IDF, cosine similarity), NumPy, SciPy |
| Media | Pillow |

## Project structure

```
aurelia/
├── manage.py
├── requirements.txt
├── db.sqlite3               # development database (sample catalog included)
├── config/                  # settings, root URLs, WSGI/ASGI
├── store/                   # catalog, product pages, reviews, wishlist, seed_store command
├── orders/                  # cart, checkout, orders
├── accounts/                # register / login / profile
├── recommender/             # AI recommendation engine
│   ├── engine.py            #   content + collaborative + hybrid models
│   ├── models.py            #   ProductView (browsing behaviour)
│   ├── tracking.py          #   record_view() used by the product page
│   ├── templatetags/        #   {% similar_products_rail %}, {% personal_recommendations %}
│   └── management/commands/ #   seed_demo_interactions, evaluate_recommender
├── templates/               # base layout, pages, partials
├── static/                  # css (tokens, base, layout, components, pages) and js
└── media/                   # product, category, collection and site images
```

## Getting started

```bash
# 1. Create and activate a virtual environment
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Create the database tables
python manage.py migrate

# 4. (Optional) load the sample catalog if db.sqlite3 is empty
python manage.py seed_store --admin      # --admin creates admin / admin12345 (development only)

# 5. Run the site
python manage.py runserver
```

Open http://127.0.0.1:8000/ — the admin panel is at http://127.0.0.1:8000/admin/.

`requirements.txt`:
```
Django>=5.0
Pillow
scikit-learn
numpy
scipy
```

### Other `seed_store` options
- `--reset` delete existing catalog data first
- `--skip-art` do not regenerate product images

## Using the recommender

The recommender learns from shopper behaviour, so a fresh database has little to learn from.

```bash
# Create 80 SYNTHETIC demo shoppers (orders, wishlists, views) so the AI has data
python manage.py seed_demo_interactions

# Measure the recommenders (leave-one-out evaluation)
python manage.py evaluate_recommender --k 5

# Remove the demo data again
python manage.py seed_demo_interactions --clear
```

Sample output on the synthetic data (top-5, 80 shoppers):

| Strategy | Hit-Rate@5 | Precision@5 | MRR |
|---|---|---|---|
| Popularity | 0.263 | 0.052 | 0.097 |
| Content-based | 0.400 | 0.080 | 0.209 |
| Collaborative | 0.675 | 0.135 | 0.332 |
| Hybrid | 0.562 | 0.113 | 0.274 |

> The demo shoppers are generated with clear taste groups, so these numbers are **not** real-world
> accuracy. Re-run the evaluation on real orders and views before quoting results.

### How a recommendation is produced
1. Visiting a product page logs a `ProductView` (once per 30 minutes per visitor).
2. The engine builds a product × product similarity matrix from product text (content) and from
   shopper behaviour (collaborative), then blends them with `RECOMMENDER_ALPHA`.
3. **Product page:** the most similar in-stock products to the one being viewed.
4. **Home page:** the visitor's history is scored against all products; items already bought, saved
   or viewed are hidden, and popular items fill any gaps.
5. The model is cached and rebuilt every `RECOMMENDER_CACHE_SECONDS`; the visitor's own history is read live.

### Using the template tags elsewhere
```django
{% load recommender_tags %}
{% similar_products_rail product %}
{% personal_recommendations count=4 title="Complete Your Look" %}
```

## Configuration

Environment variables:

| Variable | Default | Purpose |
|---|---|---|
| `DJANGO_DEBUG` | `True` | Turn off for production |
| `DJANGO_SECRET_KEY` | insecure dev key | **Required** when debug is off |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1,testserver` | Comma-separated hosts |
| `DJANGO_EMAIL_BACKEND` | console backend | Order emails print to the console in development |
| `DJANGO_SSL_REDIRECT` | `True` | Used when debug is off |

Settings in `config/settings.py`:

| Setting | Default | Purpose |
|---|---|---|
| `SHIPPING_FLAT_RATE` | `15` | Shipping fee below the free-shipping threshold |
| `FREE_SHIPPING_THRESHOLD` | `500` | Order total for free shipping |
| `MAX_CART_LINE_QTY` | `10` | Max quantity per cart line |
| `PRODUCTS_PER_PAGE` | `12` | Shop pagination |
| `RECOMMENDER_ALPHA` | `0.6` | 1.0 = content only, 0.0 = collaborative only |
| `RECOMMENDER_CACHE_SECONDS` | `300` | How often the model is rebuilt |

## Known limitations
- The recommender uses classical machine learning (scikit-learn), not deep learning, and the UI uses Django templates rather than React.
- Similarity matrices are N × N, which is fine up to a few thousand products; larger catalogs need approximate nearest-neighbour search.
- Collaborative filtering needs real orders/views to be meaningful; guest orders are not linked to a shopper.
- SQLite is for development; use PostgreSQL or MySQL in production.

## License / credits
Academic project. Product images are generated placeholders created by `seed_store`.
