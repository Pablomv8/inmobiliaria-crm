from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .models import WebInquiry


@override_settings(CRM_WEB_INQUIRY_TOKEN="local-test-inquiry-token-" + "x" * 24)
class WebInquiryTests(TestCase):
    def test_receives_and_displays_new_service_interests(self):
        manager = get_user_model().objects.create_user(username="service-inbox", role="manager")
        endpoint = reverse("receive_web_inquiry")
        self.client.force_login(manager)
        for interest, label in (("inheritance", "Tramitar una herencia"), ("finance", "Asesoramiento financiero")):
            with self.subTest(interest=interest):
                submission_id = uuid4()
                response = self.client.post(
                    endpoint,
                    {
                        "submission_id": str(submission_id), "name": "Persona interesada",
                        "email": "persona@example.org", "interest": interest,
                        "message": "Me gustaría saber más.", "privacy_version": "a" * 64,
                    },
                    content_type="application/json",
                    headers={"Authorization": "Bearer local-test-inquiry-token-" + "x" * 24},
                )
                self.assertEqual(response.status_code, 201)
                self.assertContains(self.client.get(reverse("listing_web_inquiry_detail", args=[submission_id])), label)

    def test_delivery_is_authenticated_idempotent_and_visible_to_managers(self):
        manager = get_user_model().objects.create_user(username="manager-inbox", role="manager")
        admin = get_user_model().objects.create_user(username="admin-inbox", role="admin")
        agent = get_user_model().objects.create_user(username="agent-inbox", role="agent")
        endpoint = reverse("receive_web_inquiry")
        inbox = reverse("listing_web_inquiries")
        data = {
            "submission_id": str(uuid4()), "name": "Persona interesada",
            "email": "persona@example.org", "phone": "", "interest": "visit",
            "publication_reference": "SG-ABCDEF01", "message": "Me interesa visitarlo.",
            "privacy_version": "a" * 64,
        }
        api = Client(enforce_csrf_checks=True)
        self.assertEqual(api.post(endpoint, data, content_type="application/json").status_code, 401)
        headers = {"Authorization": "Bearer local-test-inquiry-token-" + "x" * 24}
        self.assertEqual(api.post(endpoint, {**data, "email": "invalid"}, content_type="application/json", headers=headers).status_code, 400)
        self.assertEqual(api.post(endpoint, data, content_type="application/json", headers=headers).status_code, 201)
        self.assertEqual(api.post(endpoint, data, content_type="application/json", headers=headers).status_code, 200)
        inquiry = WebInquiry.objects.get()
        self.assertEqual(inquiry.status, WebInquiry.Status.NEW)

        detail = reverse("listing_web_inquiry_detail", args=[inquiry.pk])
        self.client.force_login(agent)
        self.assertNotContains(self.client.get(inbox), inquiry.name)
        self.assertEqual(self.client.get(detail).status_code, 404)
        for user in (admin, manager):
            with self.subTest(role=user.role):
                self.client.force_login(user)
                self.assertContains(self.client.get(reverse("listing_list")), f'href="{inbox}"')
                self.assertContains(self.client.get(inbox), inquiry.name)
        self.assertContains(self.client.get(inbox, {"referencia": "SG-ABCDEF01"}), inquiry.name)
        self.assertNotContains(self.client.get(inbox, {"referencia": "SG-00000000"}), inquiry.name)
        self.assertContains(self.client.get(detail), inquiry.message)
        self.assertRedirects(self.client.post(detail, {"status": "contacted", "assigned_agent": agent.pk}), detail)
        inquiry.refresh_from_db()
        self.assertEqual(inquiry.status, WebInquiry.Status.CONTACTED)
        self.assertEqual(inquiry.assigned_agent, agent)
        self.client.force_login(agent)
        self.assertContains(self.client.get(inbox), inquiry.name)
        self.assertRedirects(self.client.post(detail, {"status": "closed", "assigned_agent": manager.pk}), detail)
        inquiry.refresh_from_db()
        self.assertEqual(inquiry.status, WebInquiry.Status.CLOSED)
        self.assertEqual(inquiry.assigned_agent, agent)
