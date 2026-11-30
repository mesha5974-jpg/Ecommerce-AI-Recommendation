"""Offline evaluation: hide one item per shopper, see whether the recommender finds it again.

    python manage.py evaluate_recommender --k 5

Reports Hit-Rate@K, Precision@K, MRR and catalogue coverage for four strategies so you can
put a comparison table in your FYP report: popularity, content-based, collaborative, hybrid.
"""
import random

import numpy as np
from django.core.management.base import BaseCommand

from recommender.engine import Recommender, load_interactions


class Command(BaseCommand):
    help = "Leave-one-out evaluation of popularity / content / collaborative / hybrid recommenders."

    def add_arguments(self, parser):
        parser.add_argument("--k", type=int, default=5)
        parser.add_argument("--min-items", type=int, default=3, help="shoppers need at least this many items")
        parser.add_argument("--seed", type=int, default=7)

    def handle(self, *args, **opts):
        k, rng = opts["k"], random.Random(opts["seed"])
        full = load_interactions()
        train, test = {}, {}
        for actor, hist in full.items():
            if len(hist) < opts["min_items"]:
                continue
            held = rng.choice(sorted(hist))
            test[actor] = held
            train[actor] = {p: w for p, w in hist.items() if p != held}
        if len(test) < 5:
            self.stderr.write("Not enough shoppers with history. Try: python manage.py seed_demo_interactions")
            return

        model = Recommender(interactions=train)
        strategies = {
            "Popularity": lambda h: model.popular(k, exclude_ids=set(h)),
            "Content-based": lambda h: model.for_history(h, k, alpha=1.0),
            "Collaborative": lambda h: model.for_history(h, k, alpha=0.0),
            f"Hybrid (alpha={model.alpha})": lambda h: model.for_history(h, k),
        }
        self.stdout.write(f"\n{len(test)} shoppers evaluated, top-{k}, {model.n} products\n")
        self.stdout.write(f"{'Strategy':<22}{'HitRate@K':>10}{'Prec@K':>9}{'MRR':>8}{'Coverage':>10}")
        for name, fn in strategies.items():
            hits, rr, seen = 0, 0.0, set()
            for actor, held in test.items():
                recs = [pid for pid, _ in fn(train[actor])]
                seen.update(recs)
                if held in recs:
                    hits += 1
                    rr += 1.0 / (recs.index(held) + 1)
            n = len(test)
            self.stdout.write(f"{name:<22}{hits / n:>10.3f}{hits / (n * k):>9.3f}{rr / n:>8.3f}{len(seen) / model.n:>10.2f}")
        self.stdout.write("")
