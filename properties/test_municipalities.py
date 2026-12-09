from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from tasks.models import Street
from .forms import PropertyForm
from .geocoding import GeocodingResult, geocode_address
from .models import Property, Zone


class MunicipalityAddressTests(TestCase):
    def setUp(self):
        self.manager = get_user_model().objects.create_user(username="city-manager", role="manager")
        self.client.force_login(self.manager)
        self.zone = Zone.objects.create(name="Zona de prueba")
        self.arcos = Street.objects.create(name="Calle Real", municipality="Arcos de la Frontera")
        self.cabezas = Street.objects.create(name="Calle Real", municipality="Las Cabezas de San Juan")

    def test_suggestions_distinguish_same_name_and_province(self):
        for city, expected, province in [("arcos", "Arcos de la Frontera", "Cádiz"), ("Las Cabezas", "Las Cabezas de San Juan", "Sevilla")]:
            response = self.client.get(reverse("property_address_suggestions"), {"q": "Real", "city": city})
            self.assertEqual(response.json()["suggestions"], [{"label": "Calle Real", "street": "Calle Real", "city": expected, "province": province}])
        for city in ["Jerez", "", "Unknown"]:
            self.assertEqual(self.client.get(reverse("property_address_suggestions"), {"q": "Real", "city": city}).json(), {"suggestions": []})

    def test_new_cabezas_form_requires_postal_code_and_uses_sevilla(self):
        data = {"street": "Calle Real", "number": "12", "city": "Las Cabezas", "province": "Cádiz", "property_type": "house", "zone": self.zone.pk, "occupied_by": "owner", "assigned_agent": self.manager.pk}
        form = PropertyForm(data, user=self.manager)
        self.assertFalse(form.is_valid())
        self.assertIn("postal_code", form.errors)
        data["postal_code"] = "41730"
        form = PropertyForm(data, user=self.manager)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["city"], "Las Cabezas de San Juan")
        self.assertEqual(form.cleaned_data["province"], "Sevilla")

    @patch("properties.geocoding._geocode_with_nominatim")
    @patch("properties.geocoding._geocode_with_cartociudad")
    def test_geocoding_canonicalizes_cabezas_and_province(self, cartociudad, nominatim):
        cache.clear()
        cartociudad.return_value = GeocodingResult(Decimal("36.98"), Decimal("-5.9367"), "CartoCiudad")
        result = geocode_address("Calle Real", "12", "41730", "Las Cabezas", "Cádiz")
        self.assertIsNotNone(result)
        cartociudad.assert_called_once_with("Calle Real", "12", "41730", "Las Cabezas de San Juan", "Sevilla")
        nominatim.assert_not_called()

    @patch("properties.views.geocode_address")
    def test_cabezas_property_creation_and_geocode_endpoint(self, geocode_mock):
        geocode_mock.return_value = GeocodingResult(Decimal("36.98"), Decimal("-5.9367"), "CartoCiudad")
        data = {"street": "Calle Real", "number": "12", "postal_code": "41730", "city": "Las Cabezas de San Juan", "province": "Sevilla", "property_type": "house", "zone": self.zone.pk, "occupied_by": "owner", "assigned_agent": self.manager.pk}
        response = self.client.post(reverse("property_create"), data)
        self.assertEqual(response.status_code, 302)
        property_obj = Property.objects.get()
        self.assertEqual(property_obj.latitude, Decimal("36.980000"))
        self.assertEqual(property_obj.province, "Sevilla")
        response = self.client.post(reverse("property_geocode"), data)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["success"])
