from datetime import timedelta
from unittest import skipIf
from unittest.mock import patch

from care.emr.models import FacilityLocation
from care.emr.models.scheduling.schedule import SchedulableResource
from care.emr.models.scheduling.token import Token, TokenCategory, TokenQueue, TokenSubQueue
from care.utils.tests.base import CareAPITestBase
from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from freezegun import freeze_time
from rest_framework.authtoken.models import Token as AuthToken

from token_display import wait_times
from token_display.utils import fmt_wait

# 10:00 in Asia/Kolkata
MORNING = "2026-03-02T04:30:00Z"


class FmtWaitTestCase(SimpleTestCase):
    def test_waits(self):
        self.assertEqual(
            [fmt_wait(minutes) for minutes in (0, 1, 15, 60, 80)],
            ["Next", "About 1 min", "About 15 min", "About 1 h", "About 1 h 20 min"],
        )


class DisplayTestBase(CareAPITestBase):
    def setUp(self):
        super().setUp()
        freezer = freeze_time(MORNING)
        self.clock = freezer.start()
        self.addCleanup(freezer.stop)
        self.user = self.create_super_user(username="display-user")
        self.auth_token = AuthToken.objects.create(user=self.user)
        self.facility = self.create_facility(user=self.user)
        self.patient = self.create_patient(name="Private Name")
        self.pharmacy = self.create_queue("Pharmacy")
        self.pharmacy_counter = self.create_sub_queue(self.pharmacy, "Counter 1")

    def create_queue(self, name):
        location = FacilityLocation.objects.create(facility=self.facility, name=name)
        resource = SchedulableResource.objects.create(
            facility=self.facility, resource_type="location", location=location
        )
        return TokenQueue.objects.create(
            facility=self.facility, resource=resource, name="Queue", date=timezone.localdate()
        )

    def create_sub_queue(self, queue, name, status="active"):
        return TokenSubQueue.objects.create(facility=self.facility, resource=queue.resource, name=name, status=status)

    def create_tokens(self, queue, count, shorthand="P", **kwargs):
        category, _ = TokenCategory.objects.get_or_create(
            facility=self.facility, resource_type="location", name=shorthand, shorthand=shorthand
        )
        first = Token.objects.filter(queue=queue).count() + 1
        for number in range(first, first + count):
            self.clock.tick(timedelta(milliseconds=1))
            Token.objects.create(
                facility=self.facility,
                queue=queue,
                category=category,
                patient=self.patient,
                number=number,
                note="",
                **{"status": "CREATED", **kwargs},
            )

    def get_board(self, *sub_queues, **params):
        ids = ",".join(str(sub_queue.external_id) for sub_queue in sub_queues or [self.pharmacy_counter])
        response = self.client.get(
            reverse("sub-queues-token-display", args=[ids]), {"token": self.auth_token.key, **params}
        )
        self.assertEqual(response.status_code, 200)
        return response

    def get_waiting(self, response):
        return [
            (waiting["resource_name"], [(token["number"], token["wait"]) for token in waiting["tokens"]])
            for waiting in response.data["wait_times"]["lists"]
        ]


@skipIf(wait_times.estimate_queue_wait is None, "This CARE version has no wait estimates")
@override_settings(QUEUE_DEFAULT_SERVICE_MINUTES=15)
class WaitTimesTestCase(DisplayTestBase):
    def test_waiting_tokens_in_call_order(self):
        self.create_tokens(self.pharmacy, 1, status="IN_PROGRESS", sub_queue=self.pharmacy_counter)
        self.create_tokens(self.pharmacy, 1, sub_queue=self.pharmacy_counter)
        self.create_tokens(self.pharmacy, 2)

        response = self.get_board()

        self.assertEqual(
            self.get_waiting(response), [("Pharmacy", [("P-003", "About 30 min"), ("P-004", "About 45 min")])]
        )
        self.assertContains(response, "Updated 10:00")
        self.assertNotContains(response, "Private Name")
        self.assertNotContains(response, '<div class="tv-wait-name">')

    def test_next_token(self):
        self.create_tokens(self.pharmacy, 2)
        self.assertEqual(
            self.get_waiting(self.get_board()), [("Pharmacy", [("P-001", "Next"), ("P-002", "About 15 min")])]
        )

    def test_each_resource_is_listed_once_with_its_name(self):
        lab = self.create_queue("Lab <1>")
        rooms = [self.create_sub_queue(lab, "Room 1"), self.create_sub_queue(lab, "Room 2")]
        self.create_tokens(lab, 1, "L")
        self.create_tokens(self.pharmacy, 1)

        response = self.get_board(*rooms, self.pharmacy_counter)

        self.assertEqual([name for name, _ in self.get_waiting(response)], ["Lab <1>", "Pharmacy"])
        self.assertContains(response, '<div class="tv-wait-name">Lab &lt;1&gt;</div>')

    @override_settings(PLUGIN_CONFIGS={"token_display": {"WAIT_TIMES_TOKENS_PER_RESOURCE": 2}})
    def test_tokens_per_resource_are_limited(self):
        self.create_tokens(self.pharmacy, 4)
        self.assertEqual(len(self.get_waiting(self.get_board())[0][1]), 2)

    def test_board_with_many_resources_lists_fewer_tokens(self):
        sub_queues = []
        for index in range(8):
            queue = self.create_queue(f"Lab {index}")
            sub_queues.append(self.create_sub_queue(queue, "Room"))
            self.create_tokens(queue, 5)
        self.assertEqual({len(tokens) for _, tokens in self.get_waiting(self.get_board(*sub_queues))}, {2})

    def test_only_the_primary_queue_of_today(self):
        self.create_tokens(self.pharmacy, 1)
        self.pharmacy.is_primary = False
        self.pharmacy.save()
        self.assertIsNone(self.get_board().data["wait_times"])

        self.pharmacy.is_primary = True
        self.pharmacy.date += timedelta(days=1)
        self.pharmacy.save()
        self.assertIsNone(self.get_board().data["wait_times"])

    def test_waiting_patients_stay_when_no_room_has_a_token(self):
        self.create_tokens(self.pharmacy, 1)

        response = self.get_board(only_with_active_tokens="true")

        self.assertEqual(response.data["sub_queues"], [])
        self.assertContains(response, "P-001")
        self.assertNotContains(response, '<div class="empty-screen">')

    def test_inactive_sub_queue_does_not_list_its_resource(self):
        self.create_tokens(self.pharmacy, 1)
        closed = self.create_sub_queue(self.pharmacy, "Counter 2", status="inactive")
        self.assertContains(self.get_board(closed), '<div class="empty-screen">')

    def test_setting_and_query_parameter(self):
        self.create_tokens(self.pharmacy, 1)
        self.assertIsNone(self.get_board(wait_times="false").data["wait_times"])
        with override_settings(PLUGIN_CONFIGS={"token_display": {"SHOW_WAIT_TIMES": False}}):
            self.assertIsNone(self.get_board().data["wait_times"])
            self.assertIsNotNone(self.get_board(wait_times="true").data["wait_times"])

    def test_announcer_only_gets_the_tokens_in_service(self):
        self.create_tokens(self.pharmacy, 1, status="IN_PROGRESS", sub_queue=self.pharmacy_counter)
        self.create_tokens(self.pharmacy, 1)
        response = self.get_board(va_lang="en_IN")
        self.assertEqual(
            response.data["announcement_payload"]["sub_queues"],
            [{"id": str(self.pharmacy_counter.external_id), "token_code": "P-001"}],
        )


class BoardWithoutWaitTimesTestCase(DisplayTestBase):
    def test_nobody_waiting(self):
        self.create_tokens(self.pharmacy, 1, status="IN_PROGRESS", sub_queue=self.pharmacy_counter)
        response = self.get_board()
        self.assertContains(response, "P-001")
        self.assertNotContains(response, 'class="tv-wait')

    def test_care_without_estimates(self):
        self.create_tokens(self.pharmacy, 1, status="IN_PROGRESS", sub_queue=self.pharmacy_counter)
        self.create_tokens(self.pharmacy, 1)
        with patch.object(wait_times, "estimate_queue_wait", None):
            response = self.get_board()
            self.assertContains(self.get_board(only_with_active_tokens="true"), "P-001")
        self.assertContains(response, "P-001")
        self.assertNotContains(response, "P-002")
        self.assertNotContains(response, 'class="tv-wait')
