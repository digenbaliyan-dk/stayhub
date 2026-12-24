"""
Starting data for StayHub, taken from the KMVN demo (StayHub_Admin.html) and
the build plan's master tables. ``python manage.py seed_demo`` loads it.

Codes marked "replace with official" (for example LGD district codes) are
placeholders until the department supplies the official lists.
"""

# The 49 tourist rest houses, by cluster, exactly as in the demo.
CLUSTERS = {
    "Nainital": ["Sukhatal", "Tallital", "Snowview", "Bhowali", "Bhimtal", "Naukuchiatal", "Sattal", "Ramgarh",
                 "Mukteshwar", "Kathgodam", "Khairna", "Padampuri", "Kaladhungi", "Ramnagar", "Mohaan", "Dhudhauli",
                 "Jungle Camp Sigri", "Monal", "Parichay"],
    "Almora": ["Almora", "Binsar", "Jageshwar", "Ranikhet", "Chiliyanaula", "Kakrighat", "Shitlakhet", "Deenapani",
               "Dwarahat"],
    "Bageshwar": ["Bageshwar", "Baijnath", "Kausani", "Gwaldam"],
    "Pithoragarh": ["Pithoragarh", "Munsyari", "Birthi", "Dharchula", "Didihat", "Gangolihat", "Patal Bhuvneshwar",
                    "Chaukori", "Thal", "Berinag"],
    "Champawat": ["Champawat", "Lohaghat", "Tanakpur", "Abbott Mount", "Mayawati"],
    "Udham Singh Nagar": ["Jaspur", "Nanakmatta"],
}
# Larger properties get more and dearer rooms (as in the demo).
BIG = {"Sukhatal", "Tallital", "Snowview", "Bhimtal", "Naukuchiatal", "Almora", "Kausani", "Ranikhet", "Munsyari",
       "Pithoragarh"}

# Placeholder district codes: replace with official LGD codes.
DISTRICTS = {
    "Nainital": "UK-NTL", "Almora": "UK-ALM", "Bageshwar": "UK-BGS", "Pithoragarh": "UK-PTH",
    "Champawat": "UK-CPT", "Udham Singh Nagar": "UK-USN",
}

ROOM_CATEGORIES = [
    # code, name, short, description, max occ, size, beds, per bed, min, max, features
    ("SDX", "Super Deluxe Room", "Super Dlx", "Best view, private balcony", 3, 320, "1 king bed + extra bed on request",
     False, 4200, 6000, ["Private balcony", "Lake or valley view", "LED TV", "Room heater", "Wi-Fi"]),
    ("FS", "Family Suite", "Suite", "Two connected rooms for families", 5, 480, "1 king bed + 2 single beds",
     False, 5500, 7800, ["Two connected rooms", "Valley view", "LED TV", "Room heater", "Wi-Fi"]),
    ("CTG", "Cottage", "Cottage", "Standalone cottage with sit-out", 4, 400, "1 queen bed + 1 sofa-cum-bed",
     False, 4500, 6500, ["Private sit-out", "Fireplace", "LED TV", "Wi-Fi"]),
    ("DLX", "Deluxe Room", "Deluxe", "Spacious room with a view", 3, 260, "1 double bed + extra bed on request",
     False, 2800, 4200, ["Mountain view", "LED TV", "Room heater", "Wi-Fi"]),
    ("STD", "Standard Room", "Standard", "Comfortable and good value", 2, 200, "1 double bed",
     False, 1800, 2800, ["Hot water 24x7", "LED TV", "Wi-Fi"]),
    ("DRM", "Dormitory Bed", "Dorm", "Shared dorm, price per bed", 1, 0, "1 single bed in a shared dorm",
     True, 400, 700, ["Hot water 24x7", "Wi-Fi"]),
]

AMENITIES = ["Private balcony", "Lake or valley view", "Valley view", "Mountain view", "LED TV", "Room heater",
             "Wi-Fi", "Two connected rooms", "Private sit-out", "Fireplace", "Hot water 24x7", "Parking",
             "Restaurant", "Garden"]

ROLES = [
    # code, name, level, description
    ("SA", "Super admin", 1, "Full control: users, settings and integrations. Creates every user."),
    ("SR", "State reservation officer", 1, "Govt and protocol bookings across the state."),
    ("HOA", "Head office admin", 2, "All properties: bookings, rates and reports."),
    ("ACC", "Accounts", 2, "Bills, payments, Tally and state accounts exports for all properties."),
    ("PC", "Protocol cell", 2, "VIP and govt allotments, approvals."),
    ("RC", "Reservation centre", 2, "Central call centre bookings for all properties."),
    ("CLM", "Cluster manager", 3, "All properties in one cluster: bookings, rates, front desk and reports."),
    ("PM", "Property manager", 4, "One guest house: bookings, front desk, rates within limits."),
    ("FD", "Front desk", 5, "One guest house: bookings, check-in and check-out."),
    ("HK", "Housekeeping", 5, "One guest house: room cleaning status only."),
    ("HKS", "Housekeeping supervisor", 5, "One guest house: gives out cleaning tasks, inspects rooms, "
                                          "closes maintenance tickets."),
    ("RST", "Restaurant staff", 5, "One guest house: takes food orders, works the kitchen list, makes restaurant bills."),
]

F, V = "FULL", "VIEW"
_OPS = {"DASHBOARD": F, "APPROVALS": F, "BOOKINGS": F, "FRONTDESK": F, "HOUSEKEEPING": F, "RESTAURANT": F,
        "NIGHTAUDIT": F, "RATES": F, "GUESTS": F, "FEEDBACK": F, "REPORTS": F, "PROPERTIES": F}
# Default rights per role (anything not listed = No access). The Super admin can change these.
ROLE_PERMISSIONS = {
    "SR": {"DASHBOARD": V, "APPROVALS": F, "BOOKINGS": F, "CORPORATE": F, "RATES": V, "GUESTS": F,
           "REPORTS": F, "PROPERTIES": V, "MASTERS": V},
    "HOA": {**_OPS, "CORPORATE": F, "CHANNELS": F, "ACCOUNTS": F, "MASTERS": F, "USERS": V},
    "ACC": {"DASHBOARD": V, "APPROVALS": F, "BOOKINGS": V, "CORPORATE": F, "FRONTDESK": V, "NIGHTAUDIT": V,
            "REPORTS": F, "FEEDBACK": V, "ACCOUNTS": F, "PROPERTIES": V, "MASTERS": V},
    "PC": {"DASHBOARD": V, "APPROVALS": F, "BOOKINGS": F, "CORPORATE": F, "GUESTS": F, "REPORTS": V,
           "PROPERTIES": V},
    "RC": {"DASHBOARD": V, "BOOKINGS": F, "GUESTS": F, "RATES": V, "PROPERTIES": V},
    "CLM": {**_OPS, "CORPORATE": V, "CHANNELS": V, "ACCOUNTS": V, "MASTERS": V},
    "PM": {**_OPS, "CORPORATE": V, "ACCOUNTS": V, "MASTERS": V},
    "FD": {"DASHBOARD": V, "BOOKINGS": F, "FRONTDESK": F, "HOUSEKEEPING": V, "RESTAURANT": F, "GUESTS": F,
           "FEEDBACK": V, "PROPERTIES": V},
    "HK": {"HOUSEKEEPING": F},
    "HKS": {"HOUSEKEEPING": F, "BOOKINGS": V, "PROPERTIES": V},
    "RST": {"RESTAURANT": F},
}

# Room statuses: code, name, colour. Check-in may use VI or VC rooms only.
ROOM_STATUSES = [("VI", "Inspected, ready", "#0e9f6e"), ("VC", "Vacant clean", "#30a46c"),
                 ("VD", "Vacant dirty", "#f76b15"), ("OCC", "Occupied", "#3e63dd"), ("RES", "Reserved", "#8e4ec6"),
                 ("OOO", "Out of order", "#e5484d"), ("BLK", "Blocked", "#6f6e77")]

HK_TASK_TYPES = [("CHECKOUT", "Checkout clean", 30), ("STAYOVER", "Stayover clean", 15), ("DEEP", "Deep clean", 90),
                 ("TURNDOWN", "Turndown", 10), ("INSPECT", "Inspection", 10), ("REPAIR", "Clean after repair", 30)]

# Linen and amenities counted by housekeeping: code, name, kind, unit, usual number per room.
LINEN_ITEMS = [("BEDSHEET", "Bedsheet", "linen", "piece", 2), ("PILLOW_COVER", "Pillow cover", "linen", "piece", 2),
               ("BATH_TOWEL", "Bath towel", "linen", "piece", 2), ("HAND_TOWEL", "Hand towel", "linen", "piece", 2),
               ("BLANKET_COVER", "Blanket / duvet cover", "linen", "piece", 1),
               ("BATH_MAT", "Bath mat", "linen", "piece", 1),
               ("SOAP", "Soap", "amenity", "piece", 2), ("SHAMPOO", "Shampoo sachet", "amenity", "sachet", 2),
               ("WATER", "Drinking water bottle", "amenity", "bottle", 2),
               ("TOILET_ROLL", "Toilet roll", "amenity", "roll", 1), ("TEA_KIT", "Tea / coffee kit", "amenity", "kit", 1)]

# Standard menu, from the demo: category code, name, items (name, price before GST, vegetarian).
# Sample dishes and prices for head office to replace; a guest house can set its own price or add items.
MENU = [
    ("BREAKFAST", "Breakfast", [("Aloo paratha with curd", 180, True), ("Poha", 120, True),
                                ("Bread omelette", 140, False), ("Continental breakfast", 260, False)]),
    ("MAIN", "Main course", [("Dal makhani", 220, True), ("Paneer butter masala", 280, True),
                             ("Kumaoni thali", 320, True), ("Veg biryani", 240, True),
                             ("Chicken curry", 340, False)]),
    ("SNACKS", "Snacks", [("Veg pakora", 150, True), ("Maggi", 90, True), ("French fries", 140, True),
                          ("Momos (8 pcs)", 160, True)]),
    ("BEVERAGES", "Beverages", [("Tea", 40, True), ("Coffee", 70, True), ("Fresh lime soda", 90, True),
                                ("Mineral water", 30, True)]),
    ("DESSERTS", "Desserts", [("Bal mithai", 60, True), ("Gulab jamun (2 pcs)", 80, True)]),
]
TABLES_PER_PROPERTY = 12

APPROVAL_TYPES = [("REFUND", "Refund"), ("DISCOUNT", "Discount"), ("RATE", "Rate change"),
                  ("CREDIT", "Credit over limit"), ("BLOCKED", "Blocked guest"), ("GOVT", "Govt allotment"),
                  ("OOO", "Room out of order")]
# approval type, role, max amount, max %, needs 2nd approver. Starting values: the department to confirm.
APPROVAL_LIMITS = [("DISCOUNT", "PM", None, 10, False), ("DISCOUNT", "CLM", None, 20, False),
                   ("DISCOUNT", "HOA", None, 40, True), ("REFUND", "PM", 5000, None, False),
                   ("REFUND", "CLM", 25000, None, False), ("REFUND", "HOA", None, None, True),
                   ("RATE", "PM", None, 15, False), ("RATE", "CLM", None, 15, False), ("GOVT", "PC", None, None, False),
                   ("GOVT", "SR", None, None, False), ("CREDIT", "HOA", None, None, False),
                   ("BLOCKED", "HOA", None, None, False)]

# Why a guest is put on the block list: code, name.
BLOCK_REASONS = [("NONPAY", "Non-payment"), ("MISCONDUCT", "Misconduct"), ("DAMAGE", "Damage to property"),
                 ("FRAUD", "Fake or wrong ID"), ("OTHER", "Other")]

BOOKING_SOURCES = [
    # code, name, type, commission, collects payment, colour
    ("MMT", "MakeMyTrip", "ota", 18, True, "#e5484d"),
    ("GOIBIBO", "Goibibo", "ota", 18, True, "#f76b15"),
    ("AGODA", "Agoda", "ota", 17, True, "#8e4ec6"),
    ("EXPEDIA", "Expedia", "ota", 16, True, "#ffc53d"),
    ("BOOKINGCOM", "Booking.com", "ota", 15, True, "#0090ff"),
    ("WEB", "Own website", "web", 0, True, "#12a594"),
    ("WALKIN", "Walk-in or phone", "walkin", 0, False, "#30a46c"),
    ("GOVT", "Corporate or govt", "govt", 0, False, "#3e63dd"),
]

GUEST_CATEGORIES = [("GOVT_DUTY", "Govt on duty", True, True, "govt"),
                    ("GOVT_PVT", "Govt private visit", True, False, "govt"),
                    ("RETD_GOVT", "Retired govt", True, False, "govt"),
                    ("PUBLIC", "Public", True, False, "public"),
                    ("FOREIGN", "Foreign national", True, False, "public"),
                    ("SENIOR", "Senior citizen", True, False, "public"),
                    ("STAFF", "Staff", True, False, "free")]

FEEDBACK_SETTINGS = [
    # key, value, description
    ("feedback_message", "Namaste {guest}, thank you for staying at {place}. Please tell us how it was, it takes one "
                         "minute: {link}", "Message that asks a guest for feedback. Keep {link}; {guest} and {place} "
                                           "are filled in"),
    ("public_web_address", "", "Web address guests can open, e.g. https://stayhub.example.gov.in. Empty = the "
                               "address staff use"),
]

NIGHT_AUDIT_SETTINGS = [
    ("night_audit_from", "21:00", "Earliest time a guest house can close the day on the day itself"),
    ("night_audit_cutoff", "06:00", "Until this time, entries after midnight count on the day before if it is not "
                                    "closed yet"),
]

MODULE_LIST_NOTE = "see apps/core/menu.py"
