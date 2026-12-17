from datetime import timedelta
from io import BytesIO
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from properties.models import Property
from .models import Listing, WebPublication


def sample_photo():
    buffer = BytesIO()
    image = Image.new("RGB", (40, 30), "blue")
    exif = image.getexif()
    exif[270] = "PRIVATE-IMAGE-METADATA"
    image.save(buffer, "JPEG", exif=exif)
    return SimpleUploadedFile("exterior.jpg", buffer.getvalue(), "image/jpeg")


class WebCatalogTests(TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(override_settings(MEDIA_ROOT=directory))
        users = get_user_model().objects
        self.manager = users.create_user(username="publication-manager", role="manager")
        self.agent = users.create_user(username="publication-agent", role="agent")
        property_obj = Property.objects.create(
            street="PRIVATE-STREET", number="93", city="Arcos de la Frontera",
            province="Cádiz", property_type="house", description="PRIVATE-NOTES",
        )
        self.listing = Listing.objects.create(
            property=property_obj, listing_type="sale", owner_price=227000,
            agency_price=228000, agreed_price=229000, agent=self.manager,
        )
        self.edit_url = reverse("listing_web_publication", args=[self.listing.pk])
        self.catalog_url = reverse("public_catalog")

    def payload(self, **changes):
        return {"title": "Casa de prueba", "description": "Descripción pública", "city": "Arcos de la Frontera",
                "area_name": "Centro", "price": "230000", "cover": sample_photo(), **changes}

    def test_draft_publish_and_withdraw_only_exposes_public_data(self):
        self.client.force_login(self.manager)
        editor = self.client.get(self.edit_url).content.decode()
        self.assertLess(editor.index('aria-label="Proceso comercial"'), editor.index('class="we-layout"'))
        response = self.client.post(self.edit_url, self.payload())
        self.assertEqual(response.status_code, 302)
        item = WebPublication.objects.get(listing=self.listing)
        cover = reverse("public_catalog_cover", args=[item.pk])
        self.client.logout()
        self.assertEqual(self.client.get(self.catalog_url).json()["publications"], [])
        self.assertEqual(self.client.get(cover).status_code, 404)

        self.client.force_login(self.manager)
        response = self.client.post(
            self.edit_url, self.payload(is_published="on", gallery_images=[sample_photo()]),
        )
        self.assertEqual(response.status_code, 302)
        self.client.logout()
        response = self.client.get(self.catalog_url)
        row, = response.json()["publications"]
        self.assertEqual(row["price"], "230000.00")
        self.assertEqual(row["cover"], cover)
        self.assertEqual(row["photos"][0]["caption"], "")
        for secret in ("PRIVATE-STREET", "PRIVATE-NOTES", "227000", "228000", "229000", "owner", "listing_id"):
            self.assertNotContains(response, secret)
        for url in (cover, row["photos"][0]["url"]):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertIn("no-store", response["Cache-Control"])
            # Django's test client closes a streaming response when exhausted.
            with Image.open(BytesIO(b"".join(response.streaming_content))) as photo:
                self.assertFalse(photo.getexif())

        self.client.force_login(self.manager)
        self.assertEqual(self.client.post(self.edit_url, {"action": "withdraw"}).status_code, 302)
        self.client.logout()
        self.assertEqual(self.client.get(self.catalog_url).json()["publications"], [])
        self.assertEqual(self.client.get(cover).status_code, 404)
        self.assertEqual(self.client.get(row["photos"][0]["url"]).status_code, 404)

    def test_unavailable_listings_and_unauthorized_writes(self):
        self.client.force_login(self.agent)
        self.assertEqual(self.client.post(self.edit_url, self.payload(is_published="on")).status_code, 404)
        self.assertFalse(WebPublication.objects.exists())
        self.assertEqual(self.client.post(self.catalog_url).status_code, 405)

        self.client.force_login(self.manager)
        self.assertEqual(self.client.post(self.edit_url, self.payload(is_published="on")).status_code, 302)
        item = WebPublication.objects.get(listing=self.listing)
        image = reverse("public_catalog_cover", args=[item.pk])
        for changes in ({"workflow_status": "closed"}, {"status": "rented"},
                        {"end_date": timezone.localdate() - timedelta(days=1),
                         "start_date": timezone.localdate() - timedelta(days=2)}):
            Listing.objects.filter(pk=self.listing.pk).update(status="active", workflow_status="active", end_date=None)
            Listing.objects.filter(pk=self.listing.pk).update(**changes)
            self.assertEqual(self.client.get(self.catalog_url).json()["publications"], [])
            self.assertEqual(self.client.get(image).status_code, 404)

    def test_gallery_limit_and_replacement_in_one_save(self):
        self.client.force_login(self.manager)
        editor = self.client.get(self.edit_url)
        self.assertContains(editor, 'name="gallery_images"')
        self.assertContains(editor, "multiple")
        self.assertNotContains(editor, "Texto alternativo")

        payload = self.payload(is_published="on", gallery_images=[sample_photo() for _ in range(17)])
        self.assertEqual(self.client.post(self.edit_url, payload).status_code, 302)
        item = WebPublication.objects.get(listing=self.listing)
        saved_photos = list(item.photos.all())
        self.assertEqual(len(saved_photos), 17)
        item.photos.filter(pk=saved_photos[1].pk).update(caption="Patio")

        payload = self.payload(is_published="on")
        payload.pop("cover")
        payload["gallery_images"] = [sample_photo()]
        response = self.client.post(self.edit_url, payload)
        self.assertTrue(response.context["form"].errors.get("gallery_images"))
        self.assertEqual(item.photos.count(), 17)

        payload["gallery_images"] = [sample_photo()]
        payload["remove_photos"] = [str(saved_photos[0].pk)]
        self.assertEqual(self.client.post(self.edit_url, payload).status_code, 302)
        self.assertEqual(item.photos.count(), 17)
        self.assertFalse(item.photos.filter(pk=saved_photos[0].pk).exists())
        self.assertEqual(item.photos.get(pk=saved_photos[1].pk).caption, "Patio")

    def test_agent_can_manage_only_assigned_publications(self):
        url = reverse("listing_web_publications")
        self.client.force_login(self.agent)
        self.assertEqual(self.client.get(url).context["page_obj"].paginator.count, 0)
        self.assertContains(self.client.get(reverse("listing_list")), f'href="{url}"')
        self.assertEqual(self.client.get(self.edit_url).status_code, 404)

        Listing.objects.filter(pk=self.listing.pk).update(agent=self.agent)
        self.assertContains(self.client.get(url), self.edit_url)
        self.assertContains(self.client.get(reverse("listing_detail", args=[self.listing.pk])), self.edit_url)
        self.assertEqual(self.client.post(self.edit_url, self.payload(is_published="on")).status_code, 302)
        item = WebPublication.objects.get(listing=self.listing)
        self.assertTrue(item.is_published)
        preview = reverse("listing_web_cover_preview", args=[item.pk])
        response = self.client.get(preview)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(b"".join(response.streaming_content))

        self.assertEqual(self.client.post(self.edit_url, {"action": "withdraw"}).status_code, 302)
        item.refresh_from_db()
        self.assertFalse(item.is_published)

        Listing.objects.filter(pk=self.listing.pk).update(agent=self.manager)
        self.assertEqual(self.client.get(preview).status_code, 404)
        self.assertEqual(self.client.post(self.edit_url, {"action": "withdraw"}).status_code, 404)

    def test_management_tab_filters_by_catalog_visibility(self):
        url = reverse("listing_web_publications")
        self.client.force_login(self.manager)
        response = self.client.get(url, {"status": "missing"})
        self.assertContains(response, self.edit_url)
        self.assertEqual(response.context["page_obj"][0].publication_status, "missing")

        self.assertEqual(self.client.post(self.edit_url, self.payload()).status_code, 302)
        response = self.client.get(url, {"status": "draft", "search": "Casa de prueba"})
        self.assertEqual(response.context["page_obj"][0].publication_status, "draft")

        WebPublication.objects.filter(listing=self.listing).update(is_published=True)
        response = self.client.get(url, {"status": "published"})
        self.assertEqual(response.context["page_obj"][0].publication_status, "published")
        self.assertEqual(dict((status, count) for status, _, count in response.context["publication_filters"])["published"], 1)

        Listing.objects.filter(pk=self.listing.pk).update(status="sold")
        self.assertEqual(self.client.get(url, {"status": "published"}).context["page_obj"].paginator.count, 0)
        response = self.client.get(url, {"status": "unavailable"})
        self.assertEqual(response.context["page_obj"][0].publication_status, "unavailable")
