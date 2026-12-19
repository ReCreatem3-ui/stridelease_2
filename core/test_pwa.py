from django.test import TestCase


class ServiceWorkerTests(TestCase):
    def test_service_worker_is_served_with_root_scope(self):
        response = self.client.get("/service-worker.js")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Service-Worker-Allowed"], "/")
        self.assertIn("stridelease-static-v4", response.content.decode())
