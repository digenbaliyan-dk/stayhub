"""
Checks for guest feedback: the survey link, who may ask and reply, typed-in reviews, figures and reports.
Run with:  python manage.py test apps.feedback
"""

from datetime import timedelta
from importlib import import_module
from io import StringIO

from django.apps import apps
from django.core.cache import cache
from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APIClient

from apps.bookings.models import Booking, Guest
from apps.guests.tests import RAVI, GuestTestCase
from apps.org.models import Property
from apps.system.models import GeneralSetting
from apps.users.models import RolePermission

from . import services as F
from .models import FeedbackRequest, Review, ReviewPage

URL = "/api/feedback/"


class FeedbackTestCase(GuestTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()  # the survey's speed limit
        self.guest = APIClient()  # not logged in

    def left(self, **kw):
        """A guest who left yesterday."""
        return self.stay(**{"days_ago": 3, "nights": 2, **kw})

    def ask(self, b, client=None, code=200):
        r = (client or self.fd).post(f"{URL}ask/", {"booking": b.id}, format="json")
        self.assertEqual(r.status_code, code, r.content)
        return r.data

    def answer(self, token, code=200, **body):
        r = self.guest.post(f"/api/survey/{token}/", {"rating": 5, **body}, format="json")
        self.assertEqual(r.status_code, code, r.content)
        return r.data

    def review(self, rating=5, short_name="Sukhatal", days_ago=1, **kw):
        return Review.objects.create(**{
            "property": Property.objects.get(short_name=short_name), "source": "GOOGLE", "guest_name": "Meena Joshi",
            "date": self.today - timedelta(days=days_ago), "rating": rating, **kw})

    def get(self, what="", client=None, code=200, **params):
        r = (client or self.pm).get(f"{URL}{what}", params)
        self.assertEqual(r.status_code, code, r.content)
        return r.data

    def act(self, r, what, body=None, client=None, code=200):
        got = (client or self.pm).post(f"{URL}{r.id}/{what}/", body or {}, format="json")
        self.assertEqual(got.status_code, code, got.content)
        return got.data


class SurveyTest(FeedbackTestCase):
    def test_desk_asks_and_the_guest_answers_once(self):
        b = self.left()
        q = self.ask(b)
        self.assertEqual(q["whatsapp"], "919876500001")
        self.assertIn("Asha Rawat", q["message"])
        self.assertIn("{link}", q["message"])
        self.assertEqual(self.ask(b)["token"], q["token"])  # asking again sends the same link
        page = self.guest.get(f"/api/survey/{q['token']}/").data
        self.assertEqual((page["guest"], page["done"], page["google_url"]), ("Asha", False, ""))
        self.assertNotIn("9876500001", str(page))
        self.answer(q["token"], rating=6, code=400)
        self.answer(q["token"], rating=2, staff=0, code=400)
        self.assertTrue(self.answer(q["token"], rating=2, cleanliness=1, comment="No hot water")["done"])
        self.answer(q["token"], rating=5, code=400)
        row = self.get()["results"][0]
        self.assertEqual((row["rating"], row["comment"], row["booking"], row["source"]),
                         (2, "No hot water", b.id, "SURVEY"))
        self.assertEqual(row["areas"], [{"name": "Cleanliness", "rating": 1}])
        self.assertTrue(row["needs_reply"])
        self.ask(b, code=400)  # answered already

    def test_guest_cannot_set_anything_but_the_answer(self):
        q = self.ask(self.left())
        self.answer(q["token"], reply="x", source="GOOGLE", guest_name="Someone", is_removed=True)
        r = Review.objects.get()
        self.assertEqual((r.reply, r.source, r.guest_name, r.is_removed), ("", "SURVEY", "Asha Rawat", False))

    def test_wrong_and_old_links(self):
        self.assertEqual(self.guest.get("/api/survey/nothing/").status_code, 404)
        b = self.left()
        q = self.ask(b)
        Booking.objects.filter(pk=b.pk).update(check_out=self.today - timedelta(days=F.ANSWER_DAYS + 1))
        self.assertTrue(self.guest.get(f"/api/survey/{q['token']}/").data["over"])
        self.answer(q["token"], code=400)
        self.ask(b, code=400)

    def test_google_link_shows_to_every_guest_after_answering(self):
        ReviewPage.objects.create(property=self.prop, google_url="https://g.page/r/abc/review")
        for rating, guest in ((1, None), (5, RAVI)):
            q = self.ask(self.left(**({"guest": guest} if guest else {})))
            self.assertEqual(self.guest.get(f"/api/survey/{q['token']}/").data["google_url"], "")
            self.assertEqual(self.answer(q["token"], rating=rating)["google_url"], "https://g.page/r/abc/review")

    def test_who_may_ask(self):
        b = self.left()
        self.ask(b, self.client_for("hk.sukhatal"), code=403)
        self.ask(b, self.client_for("accounts"), code=403)  # only looks
        self.ask(self.left(short_name="Almora"), code=404)
        ahead = Booking.objects.get(pk=self.like.pk)
        self.ask(ahead, code=400)  # has not stayed yet
        self.ask(b, self.pm)
        self.assertEqual(self.fd.post(f"{URL}ask/", {}, format="json").status_code, 400)

    def test_stays_to_ask(self):
        a, b, c = self.left(), self.left(guest=RAVI), self.left(guest={"full_name": "Old", "mobile": "12"})
        self.stay(days_ago=40)
        self.left(short_name="Almora")
        self.assertEqual({r["id"] for r in self.get("stays/", self.fd)["results"]}, {a.id, b.id, c.id})
        self.assertFalse(next(r for r in self.get("stays/", self.fd)["results"] if r["id"] == c.id)["can_whatsapp"])
        self.ask(a)
        self.answer(self.ask(b)["token"], rating=4)
        got = self.get("stays/", self.fd, show="answered")
        self.assertEqual(got["counts"], {"to_ask": 1, "asked": 1, "answered": 1})
        self.assertEqual((got["results"][0]["id"], got["results"][0]["rating"]), (b.id, 4))
        self.get("stays/", self.client_for("accounts"), code=403)

    def test_stay_that_ended_early_counts_from_the_real_day(self):
        b = self.left()
        Booking.objects.filter(pk=b.pk).update(check_out=self.today + timedelta(days=5), checked_out_at=timezone.now())
        self.assertEqual(self.get("stays/", self.fd)["results"][0]["left_on"], self.today)

    def test_booking_page(self):
        b = self.left()
        self.assertTrue(self.get(f"booking/{b.id}/", self.fd)["can_ask"])
        self.answer(self.ask(b)["token"], rating=3)
        got = self.get(f"booking/{b.id}/", self.fd)
        self.assertEqual((got["can_ask"], got["review"]["rating"]), (False, 3))
        self.get(f"booking/{b.id}/", self.client_for("hk.sukhatal"), code=403)
        self.get(f"booking/{self.left(short_name='Almora').id}/", self.fd, code=404)

    def test_whatsapp_numbers(self):
        for typed, want in [("98765 43210", "919876543210"), ("09876543210", "919876543210"),
                            ("+91 98765-43210", "919876543210"), ("919876543210", "919876543210"),
                            ("+44 7700 900123", "447700900123"), ("0044 7700 900123", "447700900123"),
                            ("12345", ""), ("", "")]:
            self.assertEqual(F.whatsapp_number(Guest(mobile=typed)), want, typed)

    def test_message_can_be_changed_and_always_has_the_link(self):
        GeneralSetting.objects.filter(key="feedback_message").update(value="Dear {guest}, rate {place}")
        self.assertEqual(self.ask(self.left())["message"], f"Dear Asha Rawat, rate {self.prop.name} {{link}}")


class ReviewTest(FeedbackTestCase):
    def test_reply_and_sending_it(self):
        r = self.review(rating=1)
        self.assertEqual(self.get(show="need")["count"], 1)
        self.act(r, "delivered", code=400)
        self.act(r, "reply", {"reply": "ok"}, code=400)
        row = self.act(r, "reply", {"reply": "We are sorry, it is repaired."})
        self.assertFalse(row["needs_reply"])
        self.assertTrue(row["replied_by"])
        self.assertEqual((self.get(show="need")["count"], self.get(show="replied")["count"]), (0, 1))
        self.assertTrue(self.act(r, "delivered")["delivered_at"])
        self.assertIsNone(self.act(r, "reply", {"reply": "We are very sorry."})["delivered_at"])

    def test_desk_and_accounts_only_read(self):
        r = self.review(rating=1)
        self.assertEqual(self.get(client=self.fd)["count"], 1)
        self.act(r, "reply", {"reply": "Sorry about that"}, self.fd, code=403)
        self.act(r, "reply", {"reply": "Sorry about that"}, self.client_for("accounts"), code=403)
        self.assertEqual(self.get("options/", self.fd)["actions"], ["ask"])
        self.assertEqual(self.get("options/", self.pm)["actions"], ["reply", "ask"])
        self.get(client=self.client_for("hk.sukhatal"), code=403)

    def test_each_user_sees_only_their_part(self):
        self.review()
        other = self.review(rating=1, short_name="Almora")
        self.assertEqual(self.get()["count"], 1)
        self.assertEqual(self.get(client=self.ho)["count"], 2)
        self.assertEqual(self.get("summary/")["need_reply"], 0)
        self.act(other, "reply", {"reply": "Sorry about that"}, code=404)
        self.assertEqual(self.pm.get(f"{URL}?property={other.property_id}").status_code, 400)

    def test_typing_in_and_taking_out(self):
        body = {"property": self.prop.id, "source": "GOOGLE", "guest_name": "Meena", "date": str(self.today), "rating": 4}
        add = lambda c=self.pm, **kw: c.post(URL, {**body, **kw}, format="json")  # noqa: E731
        self.assertEqual(add().status_code, 201)
        self.assertEqual(add(c=self.fd).status_code, 403)
        self.assertEqual(add(source="SURVEY").status_code, 400)
        self.assertEqual(add(rating=0).status_code, 400)
        self.assertEqual(add(date=str(self.today + timedelta(days=1))).status_code, 400)
        self.assertEqual(add(property=Property.objects.get(short_name="Almora").id).status_code, 400)
        r = Review.objects.get()
        self.act(r, "remove", code=400)
        self.act(r, "remove", {"note": "Typed in twice"})
        self.assertEqual((self.get()["count"], self.get("summary/")["reviews"]), (0, 0))
        self.answer(self.ask(self.left())["token"], rating=1)
        self.act(Review.objects.get(source="SURVEY"), "remove", {"note": "We do not like it"}, code=400)

    def test_filters_and_summary(self):
        for n in (5, 5, 4, 2):
            self.review(rating=n)
        self.review(rating=1, source="AGODA", guest_name="Kiran", comment="Cold room")
        self.review(rating=1, days_ago=50)  # before the last 30 days
        for n in (5, 5, 5):
            self.review(rating=n, short_name="Almora")
        self.review(rating=1, short_name="Bhimtal")  # one review says too little
        s = self.get("summary/")
        self.assertEqual((s["reviews"], s["average"], s["happy"], s["need_reply"]), (5, 3.4, 3, 2))
        self.assertEqual([x["count"] for x in s["spread"]], [2, 1, 0, 1, 1])
        self.assertEqual(s["lowest"], [])  # one guest house has nothing to compare with
        ho = self.get("summary/", self.ho)
        self.assertEqual([x["name"] for x in ho["lowest"]], ["Sukhatal"])
        self.assertEqual([x["name"] for x in ho["best"]], ["Almora"])
        self.assertEqual(self.get(source="AGODA")["count"], 1)
        self.assertEqual(self.get(show="low")["count"], 2)
        self.assertEqual(self.get(search="cold")["results"][0]["guest_name"], "Kiran")
        early = str(self.today - timedelta(days=200))
        self.assertEqual(self.get("summary/", date_from=early)["trend_step"], "month")
        self.assertEqual(self.get(date_from=early)["count"], 6)

    def test_google_links(self):
        put = lambda url, c=self.pm, p=self.prop.id: c.post(  # noqa: E731
            f"{URL}google/", {"property": p, "google_url": url}, format="json").status_code
        self.assertEqual(put("https://g.page/r/abc/review"), 200)
        self.assertEqual(self.get("google/")[0]["google_url"], "https://g.page/r/abc/review")
        self.assertEqual(put("https://g.page/r/xyz/review"), 200)
        self.assertEqual(ReviewPage.objects.get().google_url, "https://g.page/r/xyz/review")
        for bad in ("http://g.page/r/abc", "https://google.com.example.org/x", "https://evilgoogle.com/x",
                    "javascript:alert(1)", "abc"):
            self.assertEqual(put(bad), 400, bad)
        self.assertEqual(put("https://g.page/x", self.fd), 403)
        self.assertEqual(put("https://g.page/x", p=Property.objects.get(short_name="Almora").id), 404)
        self.assertEqual(put(""), 200)
        self.assertFalse(ReviewPage.objects.exists())

    def test_reports_and_dashboard(self):
        self.review(rating=1, comment="=1+1")
        self.review(rating=4)
        t = self.pm.get("/api/reports/ratings/").data
        self.assertEqual(t["rows"][0][2:7], [2, 2.5, 50, 1, 1])
        self.assertEqual(t["totals"][3], 2.5)
        self.assertEqual(self.pm.get("/api/reports/feedback/").data["count"], 2)
        for key in ("ratings", "feedback"):
            for kind in ("pdf", "xlsx"):
                self.assertEqual(self.pm.get(f"/api/reports/{key}/file/?as={kind}").status_code, 200)
        self.assertEqual(self.pm.get("/api/dashboard/summary/").data["kpis"]["low_reviews_waiting"], 1)

    def test_demo_feedback_and_older_databases(self):
        self.stay()
        call_command("seed_feedback", verbosity=0, stdout=StringIO())
        n = FeedbackRequest.objects.count(), Review.objects.count()
        call_command("seed_feedback", "--if-empty", verbosity=0, stdout=StringIO())
        self.assertEqual((FeedbackRequest.objects.count(), Review.objects.count()), n)
        rights = RolePermission.objects.filter(module__code="FEEDBACK", role__code__in=["FD", "ACC"])
        rights.update(access="NONE")
        GeneralSetting.objects.filter(key="feedback_message").delete()
        import_module("apps.feedback.migrations.0002_defaults").add(apps, None)
        self.assertEqual(set(rights.values_list("access", flat=True)), {"VIEW"})
        self.assertTrue(GeneralSetting.objects.filter(key="feedback_message").exists())
