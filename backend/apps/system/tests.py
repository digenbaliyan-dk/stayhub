"""Checks for the Super admin screen, the activity log and the sign-in rules."""

import os
from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework.test import APIClient

from apps.bookings.services import own_discount_limit, tax_for
from apps.core.scoping import module_access
from apps.core.tests import SeededTestCase
from apps.finance.models import TaxRule
from apps.nightaudit.dates import setting
from apps.org.models import Cluster, OrgUnit, Property
from apps.users.models import ApprovalType, Module, PasswordPolicy, Role, User

from .models import ActivityLog, GeneralSetting

URL = "/api/super-admin/"
PASSWORD = "StayHub@2026"


def sign_in(username, password=PASSWORD):
    return APIClient().post("/api/auth/token/", {"username": username, "password": password}, format="json")


def client_with(token):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return c


class SuperAdminTest(SeededTestCase):
    def setUp(self):
        self.sa = self.client_for("superadmin")

    def put(self, path, body, status=200):
        r = self.sa.put(URL + path, body, format="json")
        self.assertEqual(r.status_code, status, r.content)
        return r

    def last(self):
        return ActivityLog.objects.first()

    def test_nobody_else_may_open_it(self):
        paths = ["overview", "clusters", "houses", "rights", "limits", "billing", "settings", "connections", "activity",
                 "activity/file"]
        for who in ("ho.admin", "state.reservations"):
            c = self.client_for(who)
            for p in paths:
                self.assertEqual(c.get(f"{URL}{p}/").status_code, 403, (who, p))
        for p in paths:
            self.assertEqual(self.sa.get(f"{URL}{p}/").status_code, 200, p)
            self.assertEqual(APIClient().get(f"{URL}{p}/").status_code, 401, p)

    # -- clusters
    def test_new_cluster_takes_guest_houses_and_manager_with_their_scope(self):
        kausani = Property.objects.get(short_name="Kausani")
        almora = User.objects.get(username="clm.almora")
        r = self.sa.post(f"{URL}clusters/", {"name": "Hill View", "properties": [kausani.id], "managers": [almora.id]},
                         format="json")
        self.assertEqual(r.status_code, 200, r.content)
        row = next(c for c in r.data["clusters"] if c["name"] == "Hill View cluster")
        self.assertEqual([p["name"] for p in row["properties"]], ["Kausani"])
        self.assertEqual([m["id"] for m in row["managers"]], [almora.id])
        kausani.refresh_from_db()
        self.assertEqual(kausani.org_unit.path, "uk.kmvn.cl-hill-view.trh-kausani")
        c = self.client_for("clm.almora")
        self.assertEqual([p["short_name"] for p in c.get("/api/properties/").data["results"]], ["Kausani"])
        self.assertIsNone(Cluster.objects.get(org_unit__code="CL-almora").manager)

    def test_cluster_name_once_and_close_only_when_empty(self):
        r = self.sa.post(f"{URL}clusters/", {"name": "almora"}, format="json")
        self.assertEqual(r.status_code, 400)
        almora = Cluster.objects.get(org_unit__code="CL-almora")
        self.assertEqual(self.sa.post(f"{URL}clusters/{almora.id}/close/").status_code, 400)
        self.sa.post(f"{URL}clusters/", {"name": "Empty"}, format="json")
        empty = Cluster.objects.get(org_unit__name="Empty cluster")
        self.put(f"clusters/{empty.id}/", {"name": "Still empty", "group_by": "manager"})
        r = self.sa.post(f"{URL}clusters/{empty.id}/close/")
        self.assertEqual(len(r.data["clusters"]), 6)
        self.assertFalse(OrgUnit.objects.get(name="Still empty cluster").is_active)

    # -- roles
    def test_role_rights_apply_at_once_but_users_and_settings_stay_with_the_super_admin(self):
        fd = Role.objects.get(code="FD")
        m = {x.code: x.id for x in Module.objects.all()}
        front = self.client_for("fd.sukhatal")
        self.assertEqual(front.get("/api/reports/options/").status_code, 403)
        self.put("rights/", {"rights": [{"role": fd.id, "module": m["REPORTS"], "access": "VIEW"}]})
        self.assertEqual(front.get("/api/reports/options/").status_code, 200)
        self.assertIn("access", self.last().text)
        self.assertEqual(self.last().changes, [{"field": "Access", "old": "No access", "new": "View only"}])
        sr = Role.objects.get(code="SR")
        self.put("rights/", {"rights": [{"role": sr.id, "module": m["USERS"], "access": "FULL"}]}, 400)
        self.put("rights/", {"rights": [{"role": sr.id, "module": m["SUPERADMIN"], "access": "VIEW"}]}, 400)
        self.put("rights/", {"rights": [{"role": Role.objects.get(code="SA").id, "module": m["USERS"], "access": "NONE"}]}, 400)
        url = "/api/masters/users/userpermissionoverride/"  # the Masters way in keeps the same rule
        self.assertEqual(self.sa.post(url, {"user": User.objects.get(username="ho.admin").id, "module": m["USERS"],
                                            "access": "FULL", "reason": "x"}, format="json").status_code, 400)

    def test_limits(self):
        pm = User.objects.get(username="pm.sukhatal")
        fd = User.objects.get(username="fd.sukhatal")
        disc = ApprovalType.objects.get(code="DISCOUNT").id
        self.assertEqual(own_discount_limit(fd), 0)
        self.put("limits/", {"limits": [{"role": pm.role_id, "type": disc, "allowed": True, "limit": "12.5"},
                                        {"role": fd.role_id, "type": disc, "allowed": True, "limit": "5"}]})
        self.assertEqual((own_discount_limit(pm), own_discount_limit(fd)), (Decimal("12.5"), 5))
        r = self.put("limits/", {"limits": [{"role": fd.role_id, "type": disc, "allowed": False}]})
        self.assertEqual(own_discount_limit(fd), 0)
        self.assertFalse([x for x in r.data["limits"] if x["role"] == fd.role_id])
        self.put("limits/", {"limits": [{"role": pm.role_id, "type": disc, "allowed": True, "limit": "101"}]}, 400)

    def test_rights_of_one_user(self):
        fd = User.objects.get(username="fd.sukhatal")
        m = {x.code: x.id for x in Module.objects.all()}
        url = f"/api/users/{fd.id}/own-rights/"

        def put(rights, reason="Covers for the manager"):
            return self.sa.put(url, {"reason": reason, "rights": rights}, format="json")

        report = {"module": m["REPORTS"], "access": "VIEW"}
        self.assertEqual(put([report], reason="").status_code, 400)
        r = put([report, {"module": m["RESTAURANT"], "access": "NONE", "valid_to": "2020-01-01"}])
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(len(r.data["own_rights"]), 2)
        fd = User.objects.get(pk=fd.pk)
        self.assertEqual((module_access(fd, "REPORTS"), module_access(fd, "RESTAURANT")), ("VIEW", "FULL"))  # one has ended
        self.assertEqual(put([], reason="").data["own_rights"], [])
        self.assertEqual(module_access(User.objects.get(pk=fd.pk), "REPORTS"), "NONE")
        self.assertEqual(put([{"module": m["USERS"], "access": "FULL"}]).status_code, 400)

    # -- tax and settings
    def test_gst_change_keeps_the_room_slabs_together(self):
        tax = {t["name"]: t["id"] for t in self.sa.get(f"{URL}billing/").data["tax"]}
        low, high = tax["Room up to Rs 7,500"], tax["Room above Rs 7,500"]
        r = self.put("billing/", {"tax": [{"id": low, "percent": "12", "up_to": 10000}, {"id": high, "percent": "18"}]})
        self.assertEqual([t["name"] for t in r.data["tax"]][:2], ["Room up to Rs 10,000", "Room above Rs 10,000"])
        for price, want in ((9000, 12), (10000, 12), (Decimal("10000.01"), 18), (20000, 18)):
            self.assertEqual(tax_for(Decimal(price), "room"), want, price)
        self.assertEqual(TaxRule.objects.get(pk=low).igst_percent, 12)
        self.put("billing/", {"tax": [{"id": low, "percent": "45"}]}, 400)

    def test_organisation_details(self):
        profile = self.sa.get(f"{URL}billing/").data["profile"]
        self.put("billing/", {"profile": {**profile, "gstin": "123"}}, 400)
        r = self.put("billing/", {"profile": {**profile, "gstin": "05aaack1234a1z5", "invoice_footer": "Come again"}})
        self.assertEqual(r.data["profile"]["gstin"], "05AAACK1234A1Z5")

    def test_settings_are_checked(self):
        self.put("settings/", {"values": {"night_audit_from": "20:30", "guest_vip_spend": "0"}})
        self.assertEqual(f"{setting('night_audit_from'):%H:%M}", "20:30")
        for bad in ({"night_audit_from": "8"}, {"night_audit_from": "09:00"}, {"night_audit_cutoff": "13:00"},
                    {"guest_vip_spend": "-1"}, {"public_web_address": "stayhub"}, {"feedback_message": "Hello"}):
            self.put("settings/", {"values": bad}, 400)
        self.put("settings/", {"values": {"public_web_address": "https://a.gov.in/"}})
        self.assertEqual(GeneralSetting.objects.get(key="public_web_address").value, "https://a.gov.in")
        self.put("settings/", {"values": {"public_web_address": ""}})
        policy = {"min_length": 10, "expiry_days": 0, "lockout_tries": 3, "idle_timeout_minutes": 60}
        self.put("settings/", {"policy": {**policy, "min_length": 4}}, 400)
        self.put("settings/", {"policy": {**policy, "lockout_tries": 1}}, 400)
        self.put("settings/", {"policy": policy})
        self.assertEqual(self.sa.get("/api/auth/me/").data["idle_minutes"], 60)

    def test_a_pasted_key_is_refused(self):
        row = self.sa.get(f"{URL}connections/").data["messages"][0]
        url = f"/api/masters/system_settings/integrationsetting/{row['id']}/"
        self.assertEqual(self.sa.patch(url, {"key_reference": "rzp_live_8f7sd6f87s6d"}, format="json").status_code, 400)
        self.assertEqual(self.sa.patch(url, {"key_reference": "SMS_API_KEY"}, format="json").status_code, 200)
        self.assertEqual(self.sa.get(f"{URL}connections/").data["messages"][0]["key_state"], "missing")
        with patch.dict(os.environ, {"SMS_API_KEY": "secret-value"}):
            r = self.sa.get(f"{URL}connections/")
        self.assertEqual(r.data["messages"][0]["key_state"], "found")
        self.assertNotIn(b"secret-value", r.content)

    # -- log
    def test_log_says_who_changed_what_and_cannot_be_edited(self):
        prop = Property.objects.get(short_name="Sukhatal")
        self.client_for("ho.admin").patch(f"/api/properties/{prop.id}/", {"open_for_booking": False}, format="json")
        row = self.last()
        self.assertEqual(row.who, "Head Office Admin (ho.admin)")
        self.assertEqual(row.changes, [{"field": "Open for booking", "old": "Yes", "new": "No"}])
        self.client_for("ho.admin").patch(f"/api/properties/{prop.id}/", {"open_for_booking": False}, format="json")
        self.assertEqual(self.last().area, "Sign-in")  # saving the same again is not a change
        with self.assertRaises(ValidationError):
            row.save()
        with self.assertRaises(ValidationError):
            row.delete()
        r = self.sa.get(f"{URL}activity/", {"q": "sukhatal", "area": "Guest houses"})
        self.assertEqual(r.data["count"], 1)
        self.assertEqual(self.sa.get(f"{URL}activity/", {"date_to": "2020-01-01"}).data["count"], 0)
        book = load_workbook(BytesIO(self.sa.get(f"{URL}activity/file/").content))
        self.assertIn("Open for booking: Yes -> No", [c.value for r in book.active for c in r])

    def test_log_never_holds_a_password(self):
        u = User.objects.get(username="fd.sukhatal")
        self.sa.post(f"/api/users/{u.id}/set_password/", {"password": "Kumaon#hills7"}, format="json")
        self.assertEqual(self.last().changes, [{"field": "password", "old": "", "new": "changed"}])
        self.assertIn("Front Desk TRH Sukhatal (fd.sukhatal)", self.last().text)

    def test_log_keeps_approval_rights(self):
        u = User.objects.get(username="pm.sukhatal")
        rights = list(ApprovalType.objects.filter(code__in=["REFUND"]).values_list("id", flat=True))
        self.sa.patch(f"/api/users/{u.id}/", {"approval_rights": rights}, format="json")
        self.assertIn("approval rights given: Refund", self.last().text)

    def test_daily_work_is_not_logged(self):
        from apps.billing.services import next_number
        from apps.rooms.models import Room, RoomStatus

        from . import activity

        room = Room.objects.first()
        request = type("R", (), {"user": User.objects.get(username="superadmin"), "META": {}})()
        token = activity._request.set(request)
        try:
            n = ActivityLog.objects.count()
            room.status = RoomStatus.objects.get(code="VD")
            room.save()
            next_number(room.property, "INV", timezone.localdate())
            self.assertFalse([x.text for x in ActivityLog.objects.all()[:ActivityLog.objects.count() - n]
                              if "Room" in x.text or "changed" in x.text])
        finally:
            activity._request.reset(token)


class SignInTest(SeededTestCase):
    def test_lock_after_wrong_passwords_and_unlock(self):
        for _ in range(4):
            self.assertIn("No active account", str(sign_in("fd.sukhatal", "wrong").data))
        self.assertIn("Too many wrong", str(sign_in("fd.sukhatal", "wrong").data))
        self.assertIn("Too many wrong", str(sign_in("fd.sukhatal").data))  # the right one is refused too
        self.assertFalse(self.client.login(username="fd.sukhatal", password=PASSWORD))  # and Django admin
        self.assertIn("locked", ActivityLog.objects.first().text)
        sa = self.client_for("superadmin")
        u = User.objects.get(username="fd.sukhatal")
        self.assertTrue(sa.get(f"/api/users/{u.id}/").data["is_locked"])
        self.assertEqual(sa.post(f"/api/users/{u.id}/unlock/").status_code, 200)
        self.assertEqual(sign_in("fd.sukhatal").status_code, 200)

    def test_lock_ends_by_itself_and_a_good_sign_in_starts_the_count_again(self):
        User.objects.filter(username="fd.sukhatal").update(locked_until=timezone.now() - timedelta(seconds=1))
        self.assertEqual(sign_in("fd.sukhatal").status_code, 200)
        for _ in range(3):
            for _ in range(4):
                sign_in("fd.sukhatal", "wrong")
            self.assertEqual(sign_in("fd.sukhatal").status_code, 200)

    def test_first_password_must_be_changed_before_anything_else(self):
        sa = self.client_for("superadmin")
        role, unit = Role.objects.get(code="FD"), OrgUnit.objects.get(code="TRH-almora")
        r = sa.post("/api/users/", {"username": "fd.almora", "password": "First#pass99", "role": role.id,
                                    "org_unit": unit.id}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        token = sign_in("fd.almora", "First#pass99").data["access"]
        c = client_with(token)
        self.assertEqual(c.get("/api/auth/me/").data["password_due"], "first")
        self.assertEqual(c.get("/api/bookings/").status_code, 403)
        change = "/api/auth/change-password/"
        for old, new in (("bad", "Own#pass2026"), ("First#pass99", "First#pass99"), ("First#pass99", "short")):
            self.assertEqual(c.post(change, {"old": old, "new": new}, format="json").status_code, 400)
        r = c.post(change, {"old": "First#pass99", "new": "Own#pass2026"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(client_with(r.data["access"]).get("/api/bookings/").status_code, 200)
        self.assertEqual(client_with(token).get("/api/bookings/").status_code, 401)  # signed out elsewhere

    def test_old_password_and_policy_length(self):
        User.objects.filter(username="fd.sukhatal").update(password_changed_at=timezone.now() - timedelta(days=91))
        c = self.client_for("fd.sukhatal")
        self.assertEqual(c.get("/api/auth/me/").data["password_due"], "old")
        PasswordPolicy.objects.update(expiry_days=0, min_length=14)
        self.assertEqual(c.get("/api/auth/me/").data["password_due"], "")
        r = c.post("/api/auth/change-password/", {"old": PASSWORD, "new": "Kumaon#hill7"}, format="json")
        self.assertIn("14 characters", str(r.data))

    def test_reset_signs_the_user_out(self):
        c = self.client_for("fd.sukhatal")
        u = User.objects.get(username="fd.sukhatal")
        self.client_for("superadmin").post(f"/api/users/{u.id}/set_password/", {"password": "Kumaon#hills7"}, format="json")
        self.assertEqual(c.get("/api/auth/me/").status_code, 401)

    def test_seed_again_keeps_changes(self):
        from io import StringIO

        from django.core.management import call_command

        TaxRule.objects.filter(code="FOOD-5").update(cgst_percent=9)
        call_command("seed_demo", if_empty=True, stdout=StringIO())
        self.assertEqual(TaxRule.objects.get(code="FOOD-5").cgst_percent, 9)
