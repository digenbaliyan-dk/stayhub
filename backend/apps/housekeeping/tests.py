"""
Checks for housekeeping: room status after check-out, cleaning and inspection, check-in only to
ready rooms, maintenance tickets that take rooms off sale, linen, lost and found, and who may do what.
Run with:  python manage.py test apps.housekeeping
"""

from datetime import timedelta
from io import StringIO

from django.core.management import call_command

from apps.bookings.tests import BookingTestCase
from apps.rooms.models import LinenItem, OutOfOrderReason, Room, RoomStatus
from apps.users.models import User

from .models import HousekeepingTask, LostFoundItem, MaintenanceTicket


class HKTestCase(BookingTestCase):
    def setUp(self):
        super().setUp()
        self.hk = self.client_for("hk.sukhatal")
        self.hk2 = self.client_for("hk2.sukhatal")
        self.hks = self.client_for("hks.sukhatal")
        self.reason = OutOfOrderReason.objects.get(code="HEATER").id

    def room_of(self, booking_id) -> Room:
        return Room.objects.select_related("status").get(
            pk=self.fd.get(f"/api/bookings/{booking_id}/").data["lines"][0]["room"])

    def stay_and_leave(self, **kw):
        """A guest checks in today and leaves again (their room is now dirty)."""
        b = self.book(start=self.today, nights=1, **kw)
        r = self.fd.post(f"/api/bookings/{b['id']}/check_in/", {"id_proof_no": "1234"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        r = self.fd.post(f"/api/bookings/{b['id']}/check_out/",
                         {"payment": {"amount": str(r.data["balance"]), "mode": self.code["payment_modes"]["CASH"]}},
                         format="json")
        self.assertEqual(r.status_code, 200, r.content)
        return b, self.room_of(b["id"])

    def task_for(self, room, code="CHECKOUT"):
        return HousekeepingTask.objects.get(room=room, date=self.today, task_type__code=code)

    def free(self, cat_id, start, nights=1):
        r = self.fd.get(f"/api/bookings/availability/?property={self.prop.id}&check_in={start}"
                        f"&check_out={start + timedelta(days=nights)}")
        return next(t for t in r.data["room_types"] if t["room_category"] == cat_id)["free"]

    def set_all(self, category_id, code):
        Room.objects.filter(property=self.prop, category_id=category_id).update(
            status=RoomStatus.objects.get(code=code))


class CleaningFlowTest(HKTestCase):
    def test_checkout_makes_room_dirty_with_a_task_then_clean_then_inspected(self):
        b, room = self.stay_and_leave()
        self.assertEqual(room.status.code, "VD")
        task = self.task_for(room)
        self.assertTrue(task.auto)
        self.assertEqual(task.booking_id, b["id"])

        sheet = LinenItem.objects.get(code="BEDSHEET").id
        self.assertEqual(self.hk.post(f"/api/housekeeping/tasks/{task.id}/start/").status_code, 200)
        r = self.hk.post(f"/api/housekeeping/tasks/{task.id}/done/", {"linen": [{"item": sheet, "quantity": 2}]},
                         format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.data["status"], "DONE")
        self.assertEqual(r.data["room_status_code"], "VC")
        self.assertEqual(task.linen.get().quantity, 2)

        # An attendant may not inspect; the supervisor may.
        self.assertEqual(self.hk.post(f"/api/housekeeping/tasks/{task.id}/inspect/", {"result": "pass"}).status_code,
                         403)
        r = self.hks.post(f"/api/housekeeping/tasks/{task.id}/inspect/", {"result": "pass"})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.data["room_status_code"], "VI")
        self.assertEqual(room.status_log.first().to_status.code, "VI")

    def test_failed_inspection_sends_room_back_to_dirty(self):
        _, room = self.stay_and_leave()
        task = self.task_for(room)
        self.hk.post(f"/api/housekeeping/tasks/{task.id}/done/", {}, format="json")
        self.assertEqual(self.hks.post(f"/api/housekeeping/tasks/{task.id}/inspect/", {"result": "fail"}).status_code,
                         400)  # must say what is wrong
        r = self.hks.post(f"/api/housekeeping/tasks/{task.id}/inspect/", {"result": "fail", "note": "Dusty shelf"})
        self.assertEqual(r.data["status"], "FAILED")
        self.assertEqual(r.data["room_status_code"], "VD")
        self.assertIn("start", self.hk.get(f"/api/housekeeping/tasks/?property={self.prop.id}").data["results"][0]
                      ["actions"])

    def test_attendant_cannot_work_a_room_given_to_someone_else(self):
        _, room = self.stay_and_leave()
        task = self.task_for(room)
        hk2 = User.objects.get(username="hk2.sukhatal")
        r = self.hks.patch(f"/api/housekeeping/tasks/{task.id}/", {"assigned_to": hk2.id}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.hk.post(f"/api/housekeeping/tasks/{task.id}/start/").status_code, 403)
        self.assertEqual(self.hk2.post(f"/api/housekeeping/tasks/{task.id}/start/").status_code, 200)
        # Only supervisors give out tasks.
        self.assertEqual(self.hk.patch(f"/api/housekeeping/tasks/{task.id}/", {"assigned_to": None},
                                       format="json").status_code, 403)

    def test_daily_list_and_auto_assign_share_work_between_attendants(self):
        cat = self.cat(self.today, 1)
        b = self.book(start=self.today, nights=3, cat=cat)
        self.fd.post(f"/api/bookings/{b['id']}/check_in/", {"id_proof_no": "1234"}, format="json")
        dirty = Room.objects.filter(property=self.prop).exclude(room_no="DORM").exclude(
            status__code="OCC").order_by("room_no")[:3]
        Room.objects.filter(pk__in=[r.pk for r in dirty]).update(status=RoomStatus.objects.get(code="VD"))
        self.assertEqual(self.hk.post("/api/housekeeping/tasks/generate/", {"property": self.prop.id}).status_code,
                         403)
        r = self.hks.post("/api/housekeeping/tasks/generate/", {"property": self.prop.id})
        self.assertEqual(r.data["made"], {"checkout": 3, "stayover": 1})
        r = self.hks.post("/api/housekeeping/tasks/auto_assign/", {"property": self.prop.id})
        self.assertEqual(r.data["assigned"], 4)
        people = set(HousekeepingTask.objects.filter(property=self.prop, date=self.today)
                     .values_list("assigned_to__username", flat=True))
        self.assertEqual(people, {"hk.sukhatal", "hk2.sukhatal"})  # attendants, not the supervisor
        mine = self.hk.get(f"/api/housekeeping/tasks/?property={self.prop.id}&mine=1").data["results"]
        self.assertTrue(mine and all(t["assigned_to_name"].startswith("Housekeeping TRH") for t in mine))

    def test_board_counts_rooms_by_status(self):
        _, room = self.stay_and_leave()
        r = self.hk.get(f"/api/housekeeping/rooms/board/?property={self.prop.id}")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.data["counts"]["VD"], 1)
        tile = next(x for x in r.data["rooms"] if x["id"] == room.id)
        self.assertEqual(tile["tasks"][0]["code"], "CHECKOUT")
        self.assertFalse(r.data["rights"]["supervise"])
        self.assertTrue(self.hks.get(f"/api/housekeeping/rooms/board/?property={self.prop.id}").data["rights"]
                        ["supervise"])

    def test_supervisor_sets_status_by_hand_but_not_out_of_order(self):
        room = Room.objects.filter(property=self.prop).exclude(room_no="DORM").first()
        url = f"/api/housekeeping/rooms/{room.id}/status/"
        self.assertEqual(self.hk.post(url, {"status": "VD", "reason": "Spill"}).status_code, 403)
        self.assertEqual(self.hks.post(url, {"status": "OOO", "reason": "Broken"}).status_code, 400)
        r = self.hks.post(url, {"status": "VD", "reason": "Spill"})
        self.assertEqual(r.data["status_code"], "VD")
        self.assertEqual(r.data["log"][0]["reason"], "Spill")


class CheckInRulesTest(HKTestCase):
    def test_check_in_refuses_a_dirty_room(self):
        cat = self.cat(self.today, 1)
        room = Room.objects.filter(property=self.prop, category_id=cat["room_category"]).first()
        room.status = RoomStatus.objects.get(code="VD")
        room.save()
        b = self.book(start=self.today, nights=1, cat=cat)
        line = b["lines"][0]["id"]
        r = self.fd.post(f"/api/bookings/{b['id']}/check_in/", {"id_proof_no": "1", "assignments": {line: room.id}},
                         format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("dirty", str(r.data))

    def test_auto_room_prefers_inspected_and_says_when_all_are_dirty(self):
        cat = self.cat(self.today, 1)
        cid = cat["room_category"]
        self.set_all(cid, "VD")
        b = self.book(start=self.today, nights=1, cat=cat)
        r = self.fd.post(f"/api/bookings/{b['id']}/check_in/", {"id_proof_no": "1"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Waiting for housekeeping", str(r.data))
        last = Room.objects.filter(property=self.prop, category_id=cid).order_by("-room_no").first()
        Room.objects.filter(pk=last.pk).update(status=RoomStatus.objects.get(code="VI"))
        r = self.fd.post(f"/api/bookings/{b['id']}/check_in/", {"id_proof_no": "1"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.data["lines"][0]["room"], last.id)
        self.assertEqual(Room.objects.get(pk=last.pk).status.code, "OCC")


class TicketTest(HKTestCase):
    def ticket(self, room, client=None, **kw):
        body = {"room": room.id, "reason": self.reason, "description": "Geyser not heating", "blocks_room": True,
                **kw}
        r = (client or self.hk).post("/api/housekeeping/tickets/", body, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return r.data

    def test_out_of_order_room_is_off_sale_and_cannot_be_checked_into(self):
        cat = self.cat(self.today, 1)
        cid = cat["room_category"]
        room = Room.objects.filter(property=self.prop, category_id=cid).first()
        before = self.free(cid, self.today)
        later = self.free(cid, self.today + timedelta(days=5))
        t = self.ticket(room, block_to=str(self.today + timedelta(days=2)))
        self.assertEqual(Room.objects.get(pk=room.pk).status.code, "OOO")
        self.assertEqual(self.free(cid, self.today), before - 1)
        self.assertEqual(self.free(cid, self.today + timedelta(days=1)), later - 1)
        self.assertEqual(self.free(cid, self.today + timedelta(days=5)), later)  # back on sale after
        b = self.book(start=self.today, nights=1, cat={**cat, "free": 1})
        r = self.fd.post(f"/api/bookings/{b['id']}/check_in/",
                         {"id_proof_no": "1", "assignments": {b["lines"][0]["id"]: room.id}}, format="json")
        self.assertEqual(r.status_code, 400)
        # The room calendar shows the block and counts it.
        cal = self.fd.get(f"/api/bookings/calendar/?property={self.prop.id}&start={self.today}&days=7").data
        row = next(r for c in cal["categories"] for r in c["rows"] if r["room"] == room.id)
        bars = [bar for lane in row["lanes"] for bar in lane if bar.get("state") == "blocked"]
        self.assertEqual(bars[0]["ticket"], t["id"])
        self.assertEqual(bars[0]["span"], 2)
        self.assertTrue(row["out_of_order"])

        # Only a supervisor resolves; the room then needs a clean after the repair.
        self.assertEqual(self.hk.post(f"/api/housekeeping/tickets/{t['id']}/resolve/", {"note": "x"}).status_code, 403)
        r = self.hks.post(f"/api/housekeeping/tickets/{t['id']}/resolve/", {"note": "New element", "cost": "850"})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(Room.objects.get(pk=room.pk).status.code, "VD")
        self.assertTrue(HousekeepingTask.objects.filter(room=room, task_type__code="REPAIR").exists())
        self.assertEqual(self.free(cid, self.today + timedelta(days=1)), later)

    def test_ticket_on_occupied_room_waits_until_the_guest_leaves(self):
        b = self.book(start=self.today, nights=1)
        r = self.fd.post(f"/api/bookings/{b['id']}/check_in/", {"id_proof_no": "1234"}, format="json")
        room = self.room_of(b["id"])
        t = self.ticket(room, client=self.fd, source="GUEST")
        self.assertIn("guest in it", t["warnings"][0])
        self.assertEqual(t["booking"], b["id"])  # complaint linked to the guest
        self.assertEqual(Room.objects.get(pk=room.pk).status.code, "OCC")
        self.fd.post(f"/api/bookings/{b['id']}/check_out/",
                     {"payment": {"amount": str(r.data["balance"]), "mode": self.code["payment_modes"]["CASH"]}},
                     format="json")
        self.assertEqual(Room.objects.get(pk=room.pk).status.code, "OOO")
        self.assertFalse(HousekeepingTask.objects.filter(room=room, task_type__code="CHECKOUT").exists())

    def test_future_block_starts_later_and_only_a_room_can_be_blocked(self):
        room = Room.objects.filter(property=self.prop).exclude(room_no="DORM").first()
        self.ticket(room, block_from=str(self.today + timedelta(days=3)), block_to=str(self.today + timedelta(days=4)))
        self.assertEqual(Room.objects.get(pk=room.pk).status.code, "VC")
        r = self.hk.post("/api/housekeeping/tickets/", {"property": self.prop.id, "location": "Kitchen",
                                                        "reason": self.reason, "description": "Chimney",
                                                        "blocks_room": True}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_cancelled_ticket_puts_room_back(self):
        room = Room.objects.filter(property=self.prop).exclude(room_no="DORM").first()
        t = self.ticket(room)
        self.hks.post(f"/api/housekeeping/tickets/{t['id']}/cancel/", {"note": "Raised by mistake"})
        self.assertEqual(Room.objects.get(pk=room.pk).status.code, "VC")
        self.assertEqual(MaintenanceTicket.objects.get(pk=t["id"]).status, "CANCELLED")


class LinenLostFoundTest(HKTestCase):
    def test_linen_summary_counts_pieces_at_the_laundry(self):
        sheet = LinenItem.objects.get(code="BEDSHEET").id
        for kind, n in [("SOILED", 20), ("RETURNED", 14), ("ISSUED", 18)]:
            r = self.hk.post("/api/housekeeping/linen/", {"property": self.prop.id, "item": sheet, "kind": kind,
                                                          "quantity": n}, format="json")
            self.assertEqual(r.status_code, 201, r.content)
        s = self.hk.get(f"/api/housekeeping/linen/summary/?property={self.prop.id}").data
        row = next(i for i in s["items"] if i["item"] == sheet)
        self.assertEqual((row["issued"], row["soiled"], row["at_laundry"]), (18, 20, 6))
        # The front desk may look but not record.
        self.assertEqual(self.fd.post("/api/housekeeping/linen/", {"property": self.prop.id, "item": sheet,
                                                                   "kind": "ISSUED", "quantity": 1}).status_code, 403)

    def test_lost_item_is_linked_to_last_guest_and_valuables_need_id_to_return(self):
        b, room = self.stay_and_leave()
        r = self.hk.post("/api/housekeeping/lost-found/", {"room": room.id, "category": "VALUABLE",
                                                           "description": "Gold ring"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        item = r.data
        self.assertEqual(item["booking"], b["id"])
        self.assertTrue(item["is_valuable"])
        self.assertEqual(self.hk.post(f"/api/housekeeping/lost-found/{item['id']}/dispose/",
                                      {"how": "HANDED_OVER", "note": "Police"}).status_code, 403)
        self.assertEqual(self.hks.post(f"/api/housekeeping/lost-found/{item['id']}/dispose/",
                                       {"how": "DISPOSED", "note": "Bin"}).status_code, 400)
        url = f"/api/housekeeping/lost-found/{item['id']}/return_item/"
        self.assertEqual(self.fd.post(url, {"returned_to": "Asha Rawat"}).status_code, 400)
        r = self.fd.post(url, {"returned_to": "Asha Rawat", "returned_id_proof": "Aadhaar XXXX1234"})
        self.assertEqual(r.data["status"], "RETURNED")

    def test_scope_hides_other_clusters(self):
        _, room = self.stay_and_leave()
        LostFoundItem.objects.create(property=self.prop, found_on=self.today, room=room, description="Cap")
        almora = self.client_for("clm.almora")
        self.assertEqual(almora.get("/api/housekeeping/lost-found/").data["count"], 0)
        self.assertEqual(almora.get("/api/housekeeping/tasks/").data["count"], 0)
        self.assertEqual(self.client_for("clm.nainital").get("/api/housekeeping/lost-found/").data["count"], 1)
        self.assertEqual(self.client_for("accounts").get("/api/housekeeping/tasks/").status_code, 403)

    def test_demo_command_loads_once(self):
        out = StringIO()
        call_command("seed_housekeeping", "--if-empty", stdout=out)
        self.assertIn("Demo housekeeping loaded", out.getvalue())
        self.assertTrue(MaintenanceTicket.objects.filter(blocks_room=True).exists())
        out = StringIO()
        call_command("seed_housekeeping", "--if-empty", stdout=out)
        self.assertEqual(out.getvalue(), "")
