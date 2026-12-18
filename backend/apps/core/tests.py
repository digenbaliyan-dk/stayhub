"""
Checks for the five-level access rules. Run with:  python manage.py test
"""

from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient

from apps.org.models import Property


class AccessRulesTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", verbosity=0)

    def client_for(self, username):
        c = APIClient()
        r = c.post("/api/auth/token/", {"username": username, "password": "StayHub@2026"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {r.data['access']}")
        return c

    def count(self, client, url):
        r = client.get(url)
        self.assertEqual(r.status_code, 200, r.content)
        return r.data["count"]

    def test_seed_loaded_49_guest_houses(self):
        self.assertEqual(Property.objects.count(), 49)

    def test_scope_follows_hierarchy(self):
        url = "/api/masters/org/property/"
        self.assertEqual(self.count(self.client_for("superadmin"), url), 49)
        self.assertEqual(self.count(self.client_for("ho.admin"), url), 49)
        self.assertEqual(self.count(self.client_for("clm.nainital"), url), 19)
        self.assertEqual(self.count(self.client_for("clm.almora"), url), 9)
        self.assertEqual(self.count(self.client_for("pm.sukhatal"), url), 1)
        self.assertEqual(self.count(self.client_for("fd.sukhatal"), url), 1)

    def test_property_manager_edits_only_own_property(self):
        c = self.client_for("pm.sukhatal")
        own = Property.objects.get(short_name="Sukhatal")
        other = Property.objects.get(short_name="Almora")
        self.assertEqual(c.patch(f"/api/masters/org/property/{own.id}/", {"phone": "05942-235000"}).status_code, 200)
        self.assertEqual(c.patch(f"/api/masters/org/property/{other.id}/", {"phone": "1"}).status_code, 404)

    def test_only_head_office_adds_guest_houses(self):
        r = self.client_for("clm.nainital").post("/api/masters/org/property/", {"name": "x"}, format="json")
        self.assertEqual(r.status_code, 403)

    def test_rates_edit_needs_cluster_level(self):
        tariff_url = "/api/masters/tariffs/tariff/"
        pm = self.client_for("pm.sukhatal")
        tid = pm.get(tariff_url).data["results"][0]["id"]
        self.assertEqual(pm.patch(f"{tariff_url}{tid}/", {"base_rate": "1"}).status_code, 403)
        clm = self.client_for("clm.nainital")
        self.assertEqual(clm.patch(f"{tariff_url}{tid}/", {"base_rate": "4000"}).status_code, 200)

    def test_only_super_admin_manages_users(self):
        self.assertEqual(self.client_for("ho.admin").get("/api/users/").status_code, 403)
        self.assertEqual(self.client_for("superadmin").get("/api/users/").status_code, 200)

    def test_menu_depends_on_role(self):
        hk = self.client_for("hk.sukhatal").get("/api/auth/me/").data
        self.assertEqual([m["code"] for m in hk["menu"]], ["HOUSEKEEPING"])
        sa = self.client_for("superadmin").get("/api/auth/me/").data
        self.assertIn("SUPERADMIN", [m["code"] for m in sa["menu"]])

    def test_global_masters_are_read_only_below_owner_level(self):
        c = self.client_for("clm.nainital")
        r = c.get("/api/masters/rooms/roomcategory/")
        self.assertEqual(r.status_code, 200)
        cid = r.data["results"][0]["id"]
        self.assertEqual(c.patch(f"/api/masters/rooms/roomcategory/{cid}/", {"name": "x"}).status_code, 403)

    def test_dashboard_is_scoped(self):
        ho = self.client_for("ho.admin").get("/api/dashboard/summary/").data
        pm = self.client_for("pm.sukhatal").get("/api/dashboard/summary/").data
        self.assertEqual(ho["kpis"]["properties"], 49)
        self.assertEqual(pm["kpis"]["properties"], 1)
        self.assertEqual(self.client_for("hk.sukhatal").get("/api/dashboard/summary/").status_code, 403)
