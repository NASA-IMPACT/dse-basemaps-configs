"""Each test breaks one rule in a copy of the real style parts and expects build.py to say so."""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import build  # noqa: E402
import checks  # noqa: E402
import common  # noqa: E402
from common import ROOT, Fail, load_json  # noqa: E402


def admin_layer(admin_layers, layer_id):
    return next(layer for layer in admin_layers["layers"] if layer["id"] == layer_id)


class Parts(unittest.TestCase):
    def setUp(self):
        self.look = "light"
        self.basemap = load_json(ROOT / "looks/light/basemap.json")
        self.admin_layers = load_json(ROOT / "admin-layers.json")
        self.colors = load_json(ROOT / "looks/light/admin-colors.json")

    def assertFails(self, fn, *args, says):
        with self.assertRaises(Fail) as caught:
            fn(*args)
        self.assertIn(says, str(caught.exception))

    def check_parts(self):
        checks.check_parts(self.look, self.basemap, self.admin_layers, self.colors)

    def check_style(self, overrides=None):
        style, _ = build.merge("test", self.basemap, self.admin_layers)
        style, _ = build.apply_layer_overrides(style, overrides or {})
        checks.check_against_recipes(style, set(self.admin_layers["sources"]))

    def test_the_real_parts_pass(self):
        for look in sorted(p.name for p in (ROOT / "looks").iterdir() if p.is_dir()):
            basemap = load_json(ROOT / f"looks/{look}/basemap.json")
            colors = load_json(ROOT / f"looks/{look}/admin-colors.json")
            checks.check_parts(look, basemap, self.admin_layers, colors)
        self.check_style()

    def test_basemap_with_mapbox_sprite(self):
        self.basemap["sprite"] = "mapbox://sprites/mapbox/dark-v11"
        self.check_parts()

    def test_basemap_with_studio_sprite(self):
        self.basemap["sprite"] = "mapbox://sprites/teamimpact/cmw9mdld4001r01s1cn4g5ko0"
        self.assertFails(self.check_parts, says="has sprite mapbox://sprites/teamimpact/")

    def test_basemap_with_country_label(self):
        self.basemap["layers"].append({"id": "country-label", "type": "symbol"})
        self.assertFails(self.check_parts, says="has layer country-label")

    def test_basemap_with_admin_layer(self):
        self.basemap["layers"].append({"id": "admin-0-boundary", "type": "background"})
        self.assertFails(self.check_parts, says="the admin- prefix is for admin-layers.json")

    def test_badly_named_admin_layer(self):
        admin_layer(self.admin_layers, "admin-1-label")["id"] = "state-names"
        self.assertFails(self.check_parts, says="state-names is not named admin-<level>-<kind>")

    def test_source_layer_not_matching_source(self):
        admin_layer(self.admin_layers, "admin-1-label")["source-layer"] = "states"
        self.assertFails(self.check_parts, says="has source-layer states")

    def test_source_url_not_matching_name(self):
        self.admin_layers["sources"]["wp_labels"]["url"] = "mapbox://teamimpact.labels"
        self.assertFails(self.check_parts, says="use mapbox://teamimpact.wp_labels")

    def test_source_without_attribution(self):
        del self.admin_layers["sources"]["wp_labels"]["attribution"]
        self.assertFails(self.check_parts, says="wp_labels has no attribution")

    def test_source_without_recipe(self):
        self.admin_layers["sources"]["rivers"] = {
            "type": "vector", "url": "mapbox://teamimpact.rivers", "attribution": "x",
        }
        self.assertFails(self.check_parts, says="no recipe at data/recipes/rivers.json")

    def test_look_missing_a_colour(self):
        del self.colors["label_halo"]
        self.assertFails(self.check_parts, says="admin-colors.json is missing label_halo (in admin-layers.json, looks/dark, looks/satellite)")

    def test_layer_below_recipe_minzoom(self):
        admin_layer(self.admin_layers, "admin-2-boundary")["minzoom"] = 5
        self.assertFails(self.check_style, says="starts at zoom 5, but data/recipes/us_county_borders.json starts at 7")

    def test_override_below_recipe_minzoom(self):
        self.assertFails(self.check_style, {"admin-1-label": {"minzoom": 2}}, says="admin-1-label starts at zoom 2")

    def test_layer_reading_dropped_attribute(self):
        admin_layer(self.admin_layers, "admin-2-label")["layout"]["text-field"] = ["get", "GEOID"]
        self.assertFails(self.check_style, says="admin-2-label reads GEOID")

    def test_token_reading_dropped_attribute(self):
        admin_layer(self.admin_layers, "admin-1-label")["layout"]["text-field"] = "{STATEFP}"
        self.assertFails(self.check_style, says="admin-1-label reads STATEFP")

    def test_all_problems_reported_at_once(self):
        self.basemap["sprite"] = "x"
        del self.colors["border"]
        with self.assertRaises(Fail) as caught:
            self.check_parts()
        self.assertIn("2 problem(s)", str(caught.exception))


class StylesFolder(unittest.TestCase):
    def test_styles_are_the_files_in_styles_in_alphabetical_order(self):
        names = common.style_names()
        self.assertTrue(names)
        self.assertEqual(names, sorted(p.stem for p in (ROOT / "styles").glob("*.json")))

    def test_every_style_names_a_look_with_both_files(self):
        for name in common.style_names():
            look = ROOT / "looks" / common.load_style(name)["look"]
            self.assertTrue((look / "basemap.json").exists(), name)
            self.assertTrue((look / "admin-colors.json").exists(), name)

    def test_style_without_a_file(self):
        with self.assertRaises(Fail) as caught:
            build.load_parts("no-such-style")
        self.assertIn("styles/no-such-style.json not found", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
