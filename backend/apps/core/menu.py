"""
Modules (menu items) of the dashboard, in display order.

The ``seed_demo`` command loads these into the Module master; the dashboard
menu shows a module only when the user's role gives View or Full access to it.
"""

MODULES = [
    # code, name, icon (lucide name), dashboard route
    ("DASHBOARD", "Dashboard", "layout-dashboard", "/dashboard"),
    ("APPROVALS", "Approvals", "badge-check", "/approvals"),
    ("BOOKINGS", "Bookings", "calendar-check", "/bookings"),
    ("CORPORATE", "Corporate & govt", "landmark", "/corporate"),
    ("FRONTDESK", "Front desk & billing", "concierge-bell", "/front-desk"),
    ("HOUSEKEEPING", "Housekeeping", "spray-can", "/housekeeping"),
    ("RESTAURANT", "Restaurant", "utensils", "/restaurant"),
    ("NIGHTAUDIT", "Night audit", "moon", "/night-audit"),
    ("RATES", "Rates & inventory", "indian-rupee", "/rates"),
    ("CHANNELS", "OTA channels", "globe", "/channels"),
    ("GUESTS", "Guests", "users-round", "/guests"),
    ("FEEDBACK", "Feedback", "message-square-heart", "/feedback"),
    ("REPORTS", "Reports & MIS", "bar-chart-3", "/reports"),
    ("ACCOUNTS", "Accounts & tax", "receipt-indian-rupee", "/accounts"),
    ("PROPERTIES", "Properties", "hotel", "/properties"),
    ("MASTERS", "Masters", "database", "/masters"),
    ("USERS", "Users & rights", "shield-check", "/users"),
    ("SUPERADMIN", "Super admin", "settings", "/super-admin"),
]
