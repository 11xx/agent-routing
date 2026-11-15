"""One edit offers a model on a profile at a set of efforts, and a seat is found by the model it runs."""

from edit_fixture import GitStoreTest
import stores
from routing_profiles import RouteRefusal, resolve

SAGE = dict(profile="implement", backend=["claude"], model="nw-sage-2",
            when="Taste-heavy implementation on the Northwind plan.", why="The operator allows Sage to implement.")
ATLAS = dict(profile="implement", backend=["claude"], model="nw-atlas-2",
             when="Specified implementation on the Northwind plan.", why="The operator narrows Atlas on implement.")


def seats(root, profile, model):
    return {row.get("variant"): row["effort"] for row in stores.load(root).policy["seat"]
            if row["profile"] == profile and row["model"] == model}


class OfferTest(GitStoreTest):
    def unchanged(self, texts):
        self.assertEqual(self.texts(), texts)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)

    def test_one_edit_seats_every_unrestricted_effort_under_derived_names(self):
        """Claim: offering a model with no effort named seats it at every
        effort the catalog leaves unrestricted, each under the variant
        `<short name>-<effort>`, in one commit, and resolve finds each seat
        by model and effort. Rejects one hand-named edit per effort, and a
        caller that must list variants before it can ask for a seat."""
        texts = self.texts()
        with self.assertRaises(stores.StoreError) as raised:
            self.apply("offer", **SAGE)
        self.assertIn("nw-sage-2 medium has no pool rank on 'northwind-plan'; pass --pool-rank medium=N",
                      str(raised.exception))
        self.unchanged(texts)
        result = self.apply("offer", pool_rank=["medium=4"], **SAGE)
        self.assertEqual(self.git("rev-list", "--count", f"{self.base}..HEAD"), "1")
        self.assertEqual(self.git("log", "-1", "--format=%s"), "data: offer nw-sage-2 on implement at medium, high")
        self.assertEqual(seats(self.root, "implement", "nw-sage-2"), {"sage-medium": "medium", "sage-high": "high"})
        self.assertEqual(sorted((row["table"], row["after"].get("variant") or row["after"]["effort"])
                                for row in result["changes"]),
                         [("seat", "sage-high"), ("seat", "sage-medium"), ("seat_rank", "medium")])
        for effort in ("medium", "high"):
            route = resolve(self.root, "implement", "claude", model="nw-sage-2", effort=effort)
            self.assertEqual((route["profile"], route["effort"]), (f"implement:sage-{effort}", effort))

    def test_the_offered_efforts_replace_the_models_seats_there(self):
        """Claim: after an offer the model's seats on that profile and
        backends are exactly the offered efforts: a seat already at an
        offered effort is untouched, the others are removed with the ranks
        they strand. Rejects an offer that only ever adds, leaving a tier
        the operator withdrew still resolvable."""
        result = self.apply("offer", effort=["medium", "xhigh"], **ATLAS)
        self.assertEqual(seats(self.root, "implement", "nw-atlas-2"), {"atlas": "medium", "atlas-xhigh": "xhigh"})
        kept = next(row for row in stores.load(self.root).policy["seat"]
                    if row["profile"] == "implement" and row.get("variant") == "atlas")
        self.assertNotEqual(kept["why"], ATLAS["why"])
        removed = [row["before"] for row in result["changes"] if row["after"] is None]
        self.assertEqual(sorted((row.get("variant") or row.get("pool"), row["effort"]) for row in removed),
                         [("atlas-high", "high"), ("northwind-plan", "high")])
        with self.assertRaises(RouteRefusal) as raised:
            resolve(self.root, "implement", "claude", model="nw-atlas-2", effort="high")
        self.assertEqual(raised.exception.kind, "model-unseated")

    def test_an_offer_that_would_remove_a_backends_default_is_refused(self):
        """Claim: an offer leaving a backend with no default seat writes
        nothing. Rejects a set edit that silently breaks the unnamed request."""
        texts = self.texts()
        with self.assertRaisesRegex(stores.StoreError, "default"):
            self.apply("offer", effort=["high"], **ATLAS)
        self.unchanged(texts)

    def test_a_refused_model_names_where_it_is_seated(self):
        """Claim: asking a profile for a model it does not seat is refused as
        `model-unseated`, naming every route that does seat the model.
        Rejects a refusal that leaves the caller to conclude the model is
        not routable at all."""
        with self.assertRaises(RouteRefusal) as raised:
            resolve(self.root, "implement", "claude", model="nw-sage-2")
        refusal = raised.exception
        self.assertEqual(refusal.kind, "model-unseated")
        self.assertIn("nw-sage-2 is seated on plan:sage on claude at high", refusal.message)
        self.assertEqual(refusal.payload()["seated"], [{"route": "plan:sage", "backends": ["claude"], "effort": "high"}])
        with self.assertRaises(RouteRefusal) as raised:
            resolve(self.root, "implement", "claude", variant_id="nope")
        self.assertIn("its variants are flat, atlas, atlas-high, trial", raised.exception.message)
