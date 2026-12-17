from datetime import date, timedelta

from django.conf import settings
from django.contrib.auth.models import Group, Permission, User
from django.core.management.base import BaseCommand, CommandError

from registry import services
from registry.models import ChangeRequest, Station


class Command(BaseCommand):
    help = "Create FICTIONAL demo data: two stations, two admins (clerk + approver), four officers."

    def handle(self, *args, **opts):
        if not settings.DEBUG:
            raise CommandError("seed_demo creates logins with public passwords; it only runs with DEBUG=1.")
        clerks, _ = Group.objects.get_or_create(name="registry_clerk")
        approvers, _ = Group.objects.get_or_create(name="registry_approver")
        base = Permission.objects.filter(codename__in=[
            "view_officer", "view_station", "view_changerequest", "add_changerequest",
            "view_report", "change_report", "view_auditentry"])
        clerks.permissions.set(base)
        approvers.permissions.set(list(base) + [Permission.objects.get(codename="approve_changerequest")])

        clerk, made = User.objects.get_or_create(username="clerk", defaults={"is_staff": True})
        if made:
            clerk.set_password("demo-clerk-pass"); clerk.save(); clerk.groups.add(clerks)
        approver, made = User.objects.get_or_create(username="approver", defaults={"is_staff": True})
        if made:
            approver.set_password("demo-approver-pass"); approver.save(); approver.groups.add(approvers)
        approver = User.objects.get(pk=approver.pk)  # reload perms

        Station.objects.get_or_create(code="DEMO-A", defaults=dict(
            name="Demo Central Station", division="Demo Division 1", official_phone="0700-000-0001"))
        Station.objects.get_or_create(code="DEMO-B", defaults=dict(
            name="Demo Riverside Station", division="Demo Division 1", official_phone="0700-000-0002"))

        exp = (date.today() + timedelta(days=365)).isoformat()
        people = [
            dict(service_number="DM10001", full_name="Ada Example", rank="Inspector", station="DEMO-A", card_expires=exp),
            dict(service_number="DM10002", full_name="Bello Sample", rank="Sergeant", station="DEMO-B", card_expires=exp),
            dict(service_number="DM10003", full_name="Chidi Placeholder", rank="Corporal", station="DEMO-A",
                 card_expires=exp, status="suspended"),
            dict(service_number="DM10004", full_name="Covert Example", rank="ASP", station="DEMO-A",
                 card_expires=exp, is_sensitive=True),
        ]
        from registry.models import Officer
        for p in people:
            if Officer.objects.filter(service_number=p["service_number"]).exists():
                continue
            cr = services.propose(clerk, ChangeRequest.Kind.CREATE, "Demo enrolment", changes=p)
            services.approve(cr, approver, "Demo approval")
        self.stdout.write(self.style.SUCCESS(
            "Demo data ready. Admin logins: clerk / demo-clerk-pass, approver / demo-approver-pass"))
