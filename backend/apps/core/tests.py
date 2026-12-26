"""
Checks for the five-level access rules. Run with:  python manage.py test
"""

from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient

from apps.org.models import Property


class SeededTestCase(TestCase):
    """Loads the demo data once; gives a logged-in API client per demo user."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", verbosity=0, stdout=StringIO())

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


class AccessRulesTest(SeededTestCase):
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

    def test_rate_card_edit_needs_head_office(self):
        tariff_url = "/api/masters/tariffs/tariff/"
        pm = self.client_for("pm.sukhatal")
        tid = pm.get(tariff_url).data["results"][0]["id"]
        self.assertEqual(pm.patch(f"{tariff_url}{tid}/", {"base_rate": "1"}).status_code, 403)
        clm = self.client_for("clm.nainital")
        self.assertEqual(clm.patch(f"{tariff_url}{tid}/", {"base_rate": "4000"}).status_code, 403)
        ho = self.client_for("ho.admin")
        self.assertEqual(ho.patch(f"{tariff_url}{tid}/", {"base_rate": "4000"}).status_code, 200)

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
        self.assertEqual(len(ho["houses"]), 49)
        self.assertIsNone(ho["arriving"])  # guest names only on the dashboard of one guest house
        self.assertEqual(sum(r["total"] for r in pm["rooms_tonight"]), pm["kpis"]["rooms"])


class PropertyAndRoomMastersTest(SeededTestCase):
    """Guest house and room screens (/api/properties/)."""

    def test_list_has_room_totals_and_matches_inventory(self):
        r = self.client_for("ho.admin").get("/api/properties/?page_size=100")
        self.assertEqual(r.data["count"], 49)
        from apps.rooms.models import PropertyRoomCategory, Room
        rooms = Room.objects.filter(is_active=True).exclude(category__sold_per_bed=True).count()
        self.assertEqual(sum(p["rooms_total"] for p in r.data["results"]), rooms)
        # Inventory counts equal the room rows, so the seed and the room table agree.
        for prc in PropertyRoomCategory.objects.filter(is_active=True).select_related("room_category"):
            qs = Room.objects.filter(property=prc.property, category=prc.room_category, is_active=True)
            expected = sum(qs.values_list("beds", flat=True)) if prc.room_category.sold_per_bed else qs.count()
            self.assertEqual(prc.count, expected, prc)

    def test_head_office_adds_a_guest_house_under_a_cluster(self):
        from apps.org.models import Cluster
        nainital = Cluster.objects.get(org_unit__code="CL-nainital")
        c = self.client_for("ho.admin")
        r = c.post("/api/properties/", {"name": "TRH Naukuchiatal Lake View", "short_name": "Lake View", "cluster": nainital.id},
                   format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.data["code"], "TRH-lake-view")
        prop = Property.objects.get(pk=r.data["id"])
        self.assertTrue(prop.org_unit.path.startswith(nainital.org_unit.path + "."))
        # The Nainital cluster manager now sees it; Almora's does not.
        self.assertEqual(self.client_for("clm.nainital").get(f"/api/properties/{prop.id}/").status_code, 200)
        self.assertEqual(self.client_for("clm.almora").get(f"/api/properties/{prop.id}/").status_code, 404)
        # Same code twice is refused.
        r = c.post("/api/properties/", {"name": "x", "short_name": "Lake View", "cluster": nainital.id}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_cluster_manager_cannot_add_a_guest_house(self):
        from apps.org.models import Cluster
        cl = Cluster.objects.get(org_unit__code="CL-nainital")
        r = self.client_for("clm.nainital").post(
            "/api/properties/", {"name": "x", "short_name": "x", "cluster": cl.id}, format="json")
        self.assertEqual(r.status_code, 403)

    def test_property_manager_edits_contact_but_not_name(self):
        own = Property.objects.get(short_name="Sukhatal")
        c = self.client_for("pm.sukhatal")
        self.assertEqual(c.patch(f"/api/properties/{own.id}/", {"phone": "05942-235111"}).status_code, 200)
        self.assertEqual(c.patch(f"/api/properties/{own.id}/", {"name": "New name"}).status_code, 403)
        self.assertEqual(c.patch(f"/api/masters/org/property/{own.id}/", {"name": "New name"}).status_code, 403)
        detail = c.get(f"/api/properties/{own.id}/").data
        self.assertIn("name", detail["locked_fields"])
        self.assertTrue(detail["room_types"])

    def test_moving_a_guest_house_moves_who_sees_it(self):
        from apps.org.models import Cluster
        prop = Property.objects.get(short_name="Sukhatal")
        almora = Cluster.objects.get(org_unit__code="CL-almora")
        r = self.client_for("ho.admin").patch(f"/api/properties/{prop.id}/", {"cluster": almora.id})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.client_for("clm.almora").get(f"/api/properties/{prop.id}/").status_code, 200)
        self.assertEqual(self.client_for("clm.nainital").get(f"/api/properties/{prop.id}/").status_code, 404)
        # Its staff still see it: their unit moved with it.
        self.assertEqual(self.client_for("pm.sukhatal").get(f"/api/properties/{prop.id}/").status_code, 200)

    def test_add_rooms_updates_inventory_and_refuses_duplicates(self):
        from apps.rooms.models import PropertyRoomCategory, RoomCategory
        prop = Property.objects.get(short_name="Sukhatal")
        dlx = RoomCategory.objects.get(code="DLX")
        before = PropertyRoomCategory.objects.filter(property=prop, room_category=dlx).values_list(
            "count", flat=True).first() or 0
        c = self.client_for("pm.sukhatal")
        url = f"/api/properties/{prop.id}/add_rooms/"
        r = c.post(url, {"room_category": dlx.id, "first_room_no": 901, "how_many": 3}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(PropertyRoomCategory.objects.get(property=prop, room_category=dlx).count, before + 3)
        r = c.post(url, {"room_category": dlx.id, "first_room_no": 903, "how_many": 2}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("903", str(r.data))
        # Switching a room off takes it out of the count.
        room_id = next(x["id"] for x in c.get(f"/api/properties/{prop.id}/rooms/").data if x["room_no"] == "901")
        self.assertEqual(c.patch(f"/api/masters/rooms/room/{room_id}/", {"is_active": False}).status_code, 200)
        self.assertEqual(PropertyRoomCategory.objects.get(property=prop, room_category=dlx).count, before + 2)

    def test_front_desk_cannot_add_rooms(self):
        from apps.rooms.models import RoomCategory
        prop = Property.objects.get(short_name="Sukhatal")
        r = self.client_for("fd.sukhatal").post(
            f"/api/properties/{prop.id}/add_rooms/",
            {"room_category": RoomCategory.objects.get(code="DLX").id, "first_room_no": 950, "how_many": 1},
            format="json")
        self.assertEqual(r.status_code, 403)


class SuperAdminUserSetupTest(SeededTestCase):
    def test_super_admin_creates_user_with_rights(self):
        from apps.org.models import OrgUnit
        from apps.users.models import ApprovalType, Role, User
        sa = self.client_for("superadmin")
        opts = sa.get("/api/users/options/").data
        self.assertTrue(opts["roles"] and opts["org_units"] and opts["approval_types"])
        pm = Role.objects.get(code="PM")
        unit = OrgUnit.objects.get(code="TRH-almora")
        refund = ApprovalType.objects.get(code="REFUND")
        r = sa.post("/api/users/", {
            "username": "pm.almora", "password": "Strong#Pass2026", "first_name": "Asha", "last_name": "Rawat",
            "role": pm.id, "org_unit": unit.id, "govt_rate_eligible": True, "approval_rights": [refund.id],
        }, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        u = User.objects.get(username="pm.almora")
        self.assertTrue(u.govt_rate_eligible)
        self.assertEqual(list(u.approval_rights.values_list("code", flat=True)), ["REFUND"])
        self.assertFalse(u.is_superuser)
        c = self.client_for_pw("pm.almora", "Strong#Pass2026")
        self.assertEqual(c.get("/api/properties/").status_code, 403)  # the first password must be changed
        c.post("/api/auth/change-password/", {"old": "Strong#Pass2026", "new": "Own#Pass2026x"}, format="json")
        c = self.client_for_pw("pm.almora", "Own#Pass2026x")
        self.assertEqual(c.get("/api/properties/").data["count"], 1)

    def client_for_pw(self, username, password):
        c = APIClient()
        r = c.post("/api/auth/token/", {"username": username, "password": password}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {r.data['access']}")
        return c

    def test_role_must_match_unit_level(self):
        from apps.org.models import OrgUnit
        from apps.users.models import Role
        r = self.client_for("superadmin").post("/api/users/", {
            "username": "x", "password": "Strong#Pass2026", "role": Role.objects.get(code="PM").id,
            "org_unit": OrgUnit.objects.get(code="CL-almora").id}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("org_unit", r.data)

    def test_super_admin_cannot_lock_self_out(self):
        from apps.users.models import User
        me = User.objects.get(username="superadmin")
        r = self.client_for("superadmin").patch(f"/api/users/{me.id}/", {"is_active": False}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_set_password_is_super_admin_only(self):
        from apps.users.models import User
        fd = User.objects.get(username="fd.sukhatal")
        url = f"/api/users/{fd.id}/set_password/"
        self.assertEqual(self.client_for("ho.admin").post(url, {"password": "Other#Pass2026"}).status_code, 403)
        self.assertEqual(self.client_for("superadmin").post(url, {"password": "short"}).status_code, 400)
        self.assertEqual(self.client_for("superadmin").post(url, {"password": "Other#Pass2026"}).status_code, 200)
        self.client_for_pw("fd.sukhatal", "Other#Pass2026")

    def test_live_setup_without_demo_users(self):
        from io import StringIO

        from apps.users.models import User
        User.objects.all().delete()
        call_command("seed_demo", "--no-demo-users", verbosity=0, stdout=StringIO())
        self.assertEqual(User.objects.count(), 0)
        call_command("create_superadmin", username="admin.kmvn", name="Ravi Kumar", password="Live#Admin2026",
                     stdout=StringIO())
        u = User.objects.get(username="admin.kmvn")
        self.assertTrue(u.is_superuser)
        self.assertEqual(u.role.code, "SA")
        self.assertEqual(self.client_for_pw("admin.kmvn", "Live#Admin2026").get("/api/users/").status_code, 200)


class MasterFormTest(SeededTestCase):
    """The entry form on the Masters screen works for every master."""

    def catalogue(self):
        from config.urls import CATALOGUE
        return CATALOGUE

    def test_every_master_describes_its_form_and_saves_unchanged(self):
        c = self.client_for("superadmin")
        for m in self.catalogue():
            with self.subTest(m["model"]):
                form = c.get(f"{m['endpoint']}form/")
                self.assertEqual(form.status_code, 200, form.content)
                self.assertTrue(form.data["can_edit"])
                rows = c.get(m["endpoint"], {"page_size": 1}).data["results"]
                if rows:
                    names = [f["name"] for f in form.data["fields"] if f["type"] != "file" and not f["fixed"]]
                    r = c.patch(f"{m['endpoint']}{rows[0]['id']}/", {n: rows[0][n] for n in names}, format="json")
                    self.assertEqual(r.status_code, 200, r.content)

    def test_form_says_what_the_user_may_do(self):
        url = "/api/masters/rooms/roomcategory/form/"
        self.assertTrue(self.client_for("ho.admin").get(url).data["can_add"])
        self.assertFalse(self.client_for("clm.nainital").get(url).data["can_add"])
        block = self.client_for("pm.sukhatal").get("/api/masters/rooms/blockfloor/form/").data
        self.assertTrue(block["can_add"])
        prop = next(f for f in block["fields"] if f["name"] == "property")
        self.assertEqual([o["label"] for o in prop["options"]], ["TRH Sukhatal"])  # only their own guest house

    def test_no_second_row_where_only_one_makes_sense(self):
        c = self.client_for("superadmin")
        for url in ("system_settings/organisationprofile", "users/passwordpolicy", "org/orglevel"):
            self.assertFalse(c.get(f"/api/masters/{url}/form/").data["can_add"], url)
        units = next(f for f in c.get("/api/masters/org/cluster/form/").data["fields"] if f["name"] == "org_unit")
        self.assertEqual([o["used"] for o in units["options"]], [True] * 6)  # each cluster unit has its cluster

    def test_mistakes_get_a_plain_message_not_a_server_error(self):
        c = self.client_for("superadmin")
        limit = c.get("/api/masters/users/approvallimit/").data["results"][0]
        r = c.post("/api/masters/users/approvallimit/", {"approval_type": limit["approval_type"], "role": limit["role"]}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("already a row with the same approval type and role", str(r.data))
        unit = c.get("/api/masters/org/orgunit/", {"level": 4}).data["results"][0]
        r = c.post("/api/masters/org/orgunit/", {"code": "x1", "name": "X", "level": 4, "parent": unit["id"]}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("exactly one level above", str(r.data))
        r = c.post("/api/masters/geography/language/", {"code": "KU", "name": "Kumaoni", "valid_from": "2027-02-01", "valid_to": "2027-01-01"}, format="json")
        self.assertIn("valid_to", r.data)

    def test_cancellation_policy_lines_are_checked(self):
        c = self.client_for("ho.admin")
        url = "/api/masters/tariffs/cancellationpolicy/"
        good = {"code": "GROUP", "name": "Groups", "slabs": [{"days_before": 15, "refund_percent": 80}]}
        self.assertEqual(c.post(url, good, format="json").status_code, 201)
        r = c.post(url, {**good, "code": "BAD", "slabs": [{"days_before": 15, "refund_percent": 180}]}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("slabs", r.data)
