from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from .models import ActionLog, Document, Property


class DocumentAccessTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="document-owner", password="test-password")
        self.client.force_login(self.user)
        self.property = Property.objects.create(owner=self.user, name="Document Plaza", address="4 File Street")
        self.other_user = get_user_model().objects.create_user(username="document-other")
        self.other_property = Property.objects.create(owner=self.other_user, name="Private Plaza", address="9 File Street")

    def make_pdf(self, name="lease.pdf"):
        return SimpleUploadedFile(name, b"%PDF-1.4 test document", content_type="application/pdf")

    def test_owner_can_upload_and_download_document(self):
        response = self.client.post(
            reverse("documents"),
            {
                "property": self.property.pk,
                "title": "Lease agreement",
                "description": "Signed lease copy",
                "file": self.make_pdf(),
            },
        )
        self.assertRedirects(response, reverse("documents"))
        document = Document.objects.get(title="Lease agreement")
        self.assertEqual(document.uploaded_by, self.user)
        self.assertTrue(ActionLog.objects.filter(user=self.user, action_type="document.uploaded").exists())

        download = self.client.get(reverse("download_document", args=[document.pk]))
        self.assertEqual(download.status_code, 200)
        self.assertEqual(download["Content-Disposition"].split(";")[0], "attachment")

    def test_user_cannot_upload_to_another_users_property(self):
        response = self.client.post(
            reverse("documents"),
            {
                "property": self.other_property.pk,
                "title": "Private file",
                "file": self.make_pdf(),
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Document.objects.filter(title="Private file").exists())

    def test_user_cannot_download_another_users_document(self):
        document = Document.objects.create(
            property=self.other_property,
            title="Other account file",
            file=self.make_pdf(),
            uploaded_by=self.other_user,
        )
        response = self.client.get(reverse("download_document", args=[document.pk]))
        self.assertEqual(response.status_code, 404)

    def test_unsupported_file_extension_is_rejected(self):
        response = self.client.post(
            reverse("documents"),
            {
                "property": self.property.pk,
                "title": "Executable",
                "file": SimpleUploadedFile("payload.exe", b"not allowed"),
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Document.objects.filter(title="Executable").exists())


class AuditLogAccessTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="audit-owner", password="test-password")
        self.client.force_login(self.user)
        self.other_user = get_user_model().objects.create_user(username="audit-other")

    def test_audit_log_only_shows_current_users_events(self):
        ActionLog.objects.create(user=self.user, action_type="payment.created", payload_snapshot={"id": 12})
        ActionLog.objects.create(user=self.other_user, action_type="document.uploaded", payload_snapshot={"id": 44})

        response = self.client.get(reverse("audit_log"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Payment.Created")
        self.assertNotContains(response, "Document.Uploaded")

    def test_audit_log_filters_by_action_type(self):
        ActionLog.objects.create(user=self.user, action_type="payment.created")
        ActionLog.objects.create(user=self.user, action_type="lease.created")

        response = self.client.get(reverse("audit_log"), {"action": "lease.created"})

        self.assertEqual(response.status_code, 200)
        visible_actions = [entry.action_type for entry in response.context["page_obj"].object_list]
        self.assertEqual(visible_actions, ["lease.created"])
