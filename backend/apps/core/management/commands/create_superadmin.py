"""
Create (or reset) the Super admin login for a live server.

    python manage.py create_superadmin
    python manage.py create_superadmin --username admin.kmvn --name "Ravi Kumar"

It asks for the password twice (it is never shown). The Super admin is
attached to the State HQ unit and is the only login that can create other
users, give govt-rate eligibility and decide who may approve what.
Run ``seed_demo --no-demo-users`` first so the roles and units exist.
"""

import getpass

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from apps.core.models import Level
from apps.org.models import OrgUnit
from apps.users.models import Role, User


class Command(BaseCommand):
    help = "Create or reset the Super admin login."

    def add_arguments(self, parser):
        parser.add_argument("--username", default=None)
        parser.add_argument("--name", default="", help='Full name, e.g. "Ravi Kumar"')
        parser.add_argument("--email", default="")
        parser.add_argument("--password", default=None,
                            help="Only for scripts; leave it out to be asked safely.")

    def handle(self, *args, **o):
        role = Role.objects.filter(code="SA").first()
        root = OrgUnit.objects.filter(level=Level.STATE_HQ, parent=None).first()
        if not role or not root:
            raise CommandError("Roles or the State HQ unit are missing. Run: python manage.py seed_demo --no-demo-users")

        username = o["username"] or input("Super admin username [superadmin]: ").strip() or "superadmin"
        user = User.objects.filter(username=username).first()
        if user and user.role_id and user.role.code != "SA":
            raise CommandError(f"{username} already exists with another role. Choose another username.")

        password = o["password"]
        while not password:
            first = getpass.getpass("Password: ")
            if first != getpass.getpass("Password again: "):
                self.stderr.write("The two passwords differ. Try again.")
                continue
            password = first
        probe = user or User(username=username, email=o["email"])
        try:
            validate_password(password, probe)
        except ValidationError as e:
            raise CommandError(" ".join(e.messages))

        created = user is None
        user = user or User(username=username)
        first, _, last = o["name"].partition(" ")
        if first:
            user.first_name, user.last_name = first, last
        if o["email"]:
            user.email = o["email"]
        user.role, user.org_unit = role, root
        user.is_superuser = user.is_staff = user.is_active = True
        user.govt_rate_eligible = True
        user.set_password(password)
        user.must_change_password = False
        user.failed_logins, user.locked_until = 0, None
        user.save()
        self.stdout.write(self.style.SUCCESS(
            f"Super admin {username} {'created' if created else 'updated'}. Sign in with it to add other users."))
