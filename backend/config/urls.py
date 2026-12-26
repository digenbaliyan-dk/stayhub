"""
StayHub web addresses.

    /admin/                 Django admin: manage every master (role-limited)
    /api/auth/token/        log in (username + password) -> access and refresh tokens
    /api/auth/me/           the signed-in user, their level, scope and menu
    /api/dashboard/summary/ KPI tiles and charts
    /api/masters/           catalogue of all master endpoints
    /api/masters/<app>/<model>/   one endpoint per master
    /api/properties/        guest houses: list, detail, add a guest house, add rooms
    /api/users/             user management (Super admin only)
    /api/bookings/          bookings: availability, quote, create, modify, cancel, check-in, check-out
    /api/form-c/            particulars of foreign guests for the FRRO (optional)
    /api/bookings/calendar/ room calendar: rooms by night for one guest house
    /api/govt-quotas/       rooms kept for govt bookings (Super admin sets them)
    /api/approvals/         govt rate, discount and refund requests waiting for a decision
    /api/folios/            front desk billing: folio charges, payments, deposits, refunds, invoice
    /api/invoices/          GST invoices and credit notes, with printable PDFs
    /api/payments/<id>/receipt/   printable receipt or refund voucher
    /api/credit/            what departments and companies owe; /api/credit/settle/ records their payment
    /api/cash-report/       daily cash report of a guest house
    /api/housekeeping/...   room status board, cleaning tasks, inspection, maintenance tickets, linen,
                            lost and found (see apps/housekeeping/api.py)
    /api/restaurant/...     food orders, kitchen tickets, restaurant bills, menu and tables
                            (see apps/restaurant/api.py)
    /api/night-audit/...    close the business day: checks, cash count, day-end report
                            (see apps/nightaudit/api.py)
    /api/rates/...          price calendar, rate card, rate changes, meal prices, rules (see apps/tariffs/api.py)
    /api/channels/...       booking sites: room mapping, updates, bookings received (see apps/channels/api.py)
    /api/reports/...        management figures and reports, as Excel or PDF (see apps/reports/api.py)
    /api/accounting/...     files for Tally, the state accounts system and the GST return
    /api/corporate/...      department and company accounts, letters asking for rooms (see apps/corporate/api.py)
    /api/guests/...         guest list, stay history, VIP, notes, block list (see apps/guests/api.py)
    /api/feedback/...       reviews, replies, survey links to send (see apps/feedback/api.py)
    /api/survey/<token>/    the survey a guest opens after the stay (no login)
    /api/auth/change-password/   a user sets their own new password
    /api/super-admin/...    clusters, role rights and limits, tax, settings, activity log (see apps/system/api.py)
    /api/docs/              interactive API documentation (Swagger)
"""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView

from apps.billing.api import (FolioViewSet, GatewayOrderViewSet, InvoiceViewSet, PaymentViewSet, cash_report,
                              credit_outstanding, credit_settle)
from apps.bookings.api import ApprovalViewSet, BookingViewSet, GovtQuotaViewSet
from apps.bookings.formc import FormCViewSet
from apps.channels.api import ChannelsViewSet
from apps.core.api import register_app_masters
from apps.corporate.api import AccountViewSet, RequisitionViewSet
from apps.feedback.api import FeedbackViewSet, survey
from apps.guests.api import GuestViewSet
from apps.housekeeping.api import HKRoomViewSet, LinenViewSet, LostFoundViewSet, TaskViewSet, TicketViewSet
from apps.core.dashboard import dashboard_summary
from apps.core.scoping import can_view
from apps.nightaudit.api import NightAuditViewSet
from apps.org.api import PropertyViewSet
from apps.reports.api import AccountingViewSet, ReportsViewSet
from apps.restaurant.api import (KitchenViewSet, MenuViewSet, OrderViewSet, RestaurantBillViewSet,
                                 TableViewSet)
from apps.tariffs.api import RatesViewSet
from apps.system.api import SuperAdminViewSet
from apps.users.api import SignInView, UserViewSet, change_password, me

admin.site.site_header = "StayHub administration"
admin.site.site_title = "StayHub"
admin.site.index_title = "Masters and settings"

router = DefaultRouter()
router.register("users", UserViewSet, basename="users")
router.register("properties", PropertyViewSet, basename="properties")
router.register("bookings", BookingViewSet, basename="bookings")
router.register("guests", GuestViewSet, basename="guests")
router.register("approvals", ApprovalViewSet, basename="approvals")
router.register("govt-quotas", GovtQuotaViewSet, basename="govt-quotas")
router.register("folios", FolioViewSet, basename="folios")
router.register("gateway-orders", GatewayOrderViewSet, basename="gateway-orders")
router.register("invoices", InvoiceViewSet, basename="invoices")
router.register("payments", PaymentViewSet, basename="payments")
router.register("housekeeping/rooms", HKRoomViewSet, basename="hk-rooms")
router.register("housekeeping/tasks", TaskViewSet, basename="hk-tasks")
router.register("housekeeping/tickets", TicketViewSet, basename="hk-tickets")
router.register("housekeeping/linen", LinenViewSet, basename="hk-linen")
router.register("housekeeping/lost-found", LostFoundViewSet, basename="hk-lost-found")
router.register("restaurant/orders", OrderViewSet, basename="rst-orders")
router.register("restaurant/kitchen", KitchenViewSet, basename="rst-kitchen")
router.register("restaurant/bills", RestaurantBillViewSet, basename="rst-bills")
router.register("restaurant/menu", MenuViewSet, basename="rst-menu")
router.register("restaurant/tables", TableViewSet, basename="rst-tables")

router.register("night-audit", NightAuditViewSet, basename="night-audit")
router.register("rates", RatesViewSet, basename="rates")
router.register("channels", ChannelsViewSet, basename="channels")
router.register("reports", ReportsViewSet, basename="reports")
router.register("accounting", AccountingViewSet, basename="accounting")
router.register("form-c", FormCViewSet, basename="form-c")
router.register("corporate/accounts", AccountViewSet, basename="corporate-accounts")
router.register("corporate/requisitions", RequisitionViewSet, basename="corporate-requisitions")
router.register("feedback", FeedbackViewSet, basename="feedback")
router.register("super-admin", SuperAdminViewSet, basename="super-admin")

CATALOGUE = []
for label in ["geography", "org", "users", "rooms", "guests", "tariffs", "finance", "sales_channels",
              "system_settings"]:
    CATALOGUE += register_app_masters(router, label)


@extend_schema(responses=OpenApiTypes.OBJECT)
@api_view(["GET"])
def masters_catalogue(request):
    """Every master the user may at least view, grouped by category."""
    return Response([m for m in CATALOGUE if can_view(request.user, m["module"])])


@extend_schema(responses=OpenApiTypes.OBJECT)
@api_view(["GET"])
def health(request):
    return Response({"status": "ok"})


dashboard_summary.cls.module = "DASHBOARD"
for view in (credit_outstanding, credit_settle, cash_report):
    view.cls.module = None  # these check Front desk / Accounts / Corporate rights themselves
health.cls.permission_classes = []
health.cls.authentication_classes = []

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health/", health),
    path("api/auth/token/", SignInView.as_view(), name="token"),
    path("api/auth/token/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
    path("api/auth/me/", me),
    path("api/auth/change-password/", change_password),
    path("api/dashboard/summary/", dashboard_summary),
    path("api/masters/", masters_catalogue),
    path("api/credit/", credit_outstanding),
    path("api/credit/settle/", credit_settle),
    path("api/cash-report/", cash_report),
    path("api/survey/<str:token>/", survey),
    path("api/", include(router.urls)),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
