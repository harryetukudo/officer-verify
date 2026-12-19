"""FICTIONAL demo data, so every screen has something to show. Runs only with DEBUG=1.

Every person, station and phone number here is made up. Service numbers start with DM.
"""
from datetime import date, timedelta

from django.conf import settings
from django.contrib.auth.models import Group, Permission, User
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from registry import services
from registry.models import ChangeRequest, Officer, Station

STATIONS = [
    ("DEMO-A", "Demo Central Station", "Demo Division 1", "0700-000-0001"),
    ("DEMO-B", "Demo Riverside Station", "Demo Division 1", "0700-000-0002"),
    ("DEMO-C", "Demo Market Road Station", "Demo Division 1", "0700-000-0003"),
    ("DEMO-D", "Demo Airport Road Station", "Demo Division 1", "0700-000-0004"),
]

# (service number, name, rank, station, extra)
OFFICERS = [
    ("DM10001", "Ada Example", "Inspector", "DEMO-A", {}),
    ("DM10002", "Bello Sample", "Sergeant", "DEMO-B", {}),
    ("DM10003", "Chidi Placeholder", "Corporal", "DEMO-A", {"status": "suspended"}),
    ("DM10004", "Covert Example", "ASP", "DEMO-A", {"is_sensitive": True}),
    ("DM10005", "Funke Testcase", "Superintendent of Police", "DEMO-C", {}),
    ("DM10006", "Garba Mockdata", "Constable", "DEMO-C", {}),
    ("DM10007", "Halima Fictional", "Inspector", "DEMO-D", {}),
    ("DM10008", "Ifeanyi Demo", "Sergeant", "DEMO-D", {"card_days": -20}),  # card expired
    ("DM10009", "Jide Invented", "Corporal", "DEMO-B", {"status": "dismissed"}),
    ("DM10010", "Kemi Notreal", "Deputy Superintendent of Police", "DEMO-A", {}),
    ("DM10011", "Lawal Pretend", "Constable", "DEMO-B", {"status": "retired"}),
    ("DM10012", "Musa Madeup", "Inspector", "DEMO-C", {}),
]

REPORTS = [
    # category, description, location, days ago, status, public update, anonymous, channel
    ("impersonation", "Two men in black at the junction said they were police and asked for money. "
     "They had no ID cards.", "Demo Market junction", 9, "referred",
     "Referred to the Demo Division investigation team.", True, "web"),
    ("extortion", "Officer at a checkpoint asked for N2,000 to let our bus pass.", "Demo Airport Road",
     6, "under_review", "", False, "ussd"),
    ("commendation", "Inspector at Demo Central helped my mother find her lost bag. Very kind.",
     "Demo Central Station", 4, "closed", "Thank you. Your message was passed to the officer.", True, "web"),
    ("misconduct", "Officer shouted at traders and kicked over a stall.", "Demo Market Road", 2,
     "received", "", True, "sms"),
    ("impersonation", "A man showed a card but the QR code said it was not valid.", "Demo Riverside", 1,
     "received", "", True, "app"),
]


class Command(BaseCommand):
    help = "Create FICTIONAL demo data: stations, officers, admins, change requests and reports."

    def handle(self, *args, **opts):
        if not settings.DEBUG:
            raise CommandError("seed_demo creates logins with public passwords; it only runs with DEBUG=1.")
        clerk, approver = self.users()
        for code, name, division, phone in STATIONS:
            Station.objects.get_or_create(code=code, defaults=dict(name=name, division=division,
                                                                   official_phone=phone))
        made = self.officers(clerk, approver)
        if made:  # first run only, so repeated runs don't pile up requests
            self.change_requests(clerk, approver)
            self.reports()
        self.stdout.write(self.style.SUCCESS(
            "Demo data ready. Admin logins: clerk / demo-clerk-pass, approver / demo-approver-pass"))

    def users(self):
        clerks, _ = Group.objects.get_or_create(name="registry_clerk")
        approvers, _ = Group.objects.get_or_create(name="registry_approver")
        base = Permission.objects.filter(codename__in=[
            "view_officer", "view_station", "view_changerequest", "add_changerequest",
            "view_report", "change_report", "view_auditentry"])
        clerks.permissions.set(base)
        approvers.permissions.set(list(base) + [Permission.objects.get(codename="approve_changerequest")])
        users = []
        for name, group in (("clerk", clerks), ("approver", approvers)):
            user, created = User.objects.get_or_create(username=name, defaults={"is_staff": True})
            if created:
                user.set_password(f"demo-{name}-pass")
                user.save()
                user.groups.add(group)
            users.append(User.objects.get(pk=user.pk))  # reload permissions
        return users

    def officers(self, clerk, approver) -> int:
        made = 0
        for sn, name, rank, station, extra in OFFICERS:
            if Officer.objects.filter(service_number=sn).exists():
                continue
            extra = dict(extra)
            days = extra.pop("card_days", 365)
            changes = dict(service_number=sn, full_name=name, rank=rank, station=station,
                           card_expires=(date.today() + timedelta(days=days)).isoformat(), **extra)
            cr = services.propose(clerk, ChangeRequest.Kind.CREATE, "Demo enrolment", changes=changes)
            services.approve(cr, approver, "Checked against the demo nominal roll")
            made += 1
        return made

    def change_requests(self, clerk, approver):
        ada = Officer.objects.get(service_number="DM10001")
        services.propose(clerk, ChangeRequest.Kind.UPDATE, "Posted to Riverside from Monday (demo posting order)",
                         officer=ada, changes={"station": "DEMO-B"})
        garba = Officer.objects.get(service_number="DM10006")
        services.propose(clerk, ChangeRequest.Kind.UPDATE, "Promotion list (demo)",
                         officer=garba, changes={"rank": "Corporal"})
        halima = Officer.objects.get(service_number="DM10007")
        services.propose(clerk, ChangeRequest.Kind.REISSUE_CARD, "Card reported lost (demo)", officer=halima)
        musa = Officer.objects.get(service_number="DM10012")
        cr = services.propose(clerk, ChangeRequest.Kind.UPDATE, "Mark as sensitive", officer=musa,
                              changes={"is_sensitive": True})
        services.reject(cr, approver, "No assignment order attached. Resubmit with the order number.")

    def reports(self):
        from public.models import Report
        for cat, desc, loc, days, status, update, anon, channel in REPORTS:
            r = Report.objects.create(
                category=cat, description=desc, location=loc, status=status, public_update=update,
                anonymous=anon, channel=channel, contact_phone="" if anon else "0800-000-0000",
                incident_at=timezone.now() - timedelta(days=days))
            Report.objects.filter(pk=r.pk).update(created_at=timezone.now() - timedelta(days=days))
