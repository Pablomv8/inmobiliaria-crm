import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command, CommandError
from django.test import TestCase
from django.urls import reverse

from .models import Street, Task
from .street_import import save_streets


CABEZAS = "Las Cabezas de San Juan"
ARCOS = "Arcos de la Frontera"


class MunicipalityStreetTests(TestCase):
    def test_snapshot_import_is_idempotent_and_preserves_arcos(self):
        arcos = Street.objects.create(name="Calle San Nicolás", municipality=ARCOS)
        snapshot = Path(settings.BASE_DIR) / "tasks/data/las_cabezas_streets.json"
        for _ in range(2):
            call_command("import_las_cabezas_streets", file=snapshot, stdout=StringIO())
        self.assertEqual(Street.objects.filter(municipality=CABEZAS).count(), 386)
        self.assertTrue(Street.objects.filter(pk=arcos.pk, municipality=ARCOS).exists())
        self.assertTrue(Street.objects.filter(name=arcos.name, municipality=CABEZAS).exists())
        for street in Street.objects.filter(municipality=CABEZAS):
            self.assertEqual(street.geometry["type"], "MultiLineString")
            self.assertTrue(street.external_ids)
            for line in street.geometry["coordinates"]:
                self.assertGreaterEqual(len(line), 2)
                for longitude, latitude in line:
                    self.assertTrue(-6.1 < longitude < -5.8 and 36.9 < latitude < 37.1)

    def test_prune_is_scoped_to_the_imported_municipality(self):
        arcos = Street.objects.create(name="Calle Existente", municipality=ARCOS)
        stale = Street.objects.create(name="Calle Antigua", municipality=CABEZAS)
        save_streets([{"name": "Calle Nueva", "normalized_name": "calle nueva", "external_ids": [1], "geometry": {}}], municipality=CABEZAS, prune=True)
        self.assertTrue(Street.objects.filter(pk=arcos.pk).exists())
        self.assertFalse(Street.objects.filter(pk=stale.pk).exists())

    def test_incomplete_overpass_response_cannot_prune_catalog(self):
        street = Street.objects.create(name="Calle Existente", municipality=CABEZAS)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "incomplete.json"
            path.write_text(json.dumps({"remark": "runtime error: timeout", "elements": []}), encoding="utf-8")
            with self.assertRaises(CommandError):
                call_command("import_las_cabezas_streets", file=path, prune=True, stdout=StringIO())
        self.assertTrue(Street.objects.filter(pk=street.pk).exists())

    def test_cabezas_streets_can_be_selected_saved_and_edited(self):
        user = get_user_model().objects.create_user(username="municipalities-manager", role="manager")
        self.client.force_login(user)
        arcos = Street.objects.create(name="Calle Real", municipality=ARCOS)
        cabezas = Street.objects.create(name="Calle Real", municipality=CABEZAS, geometry={"type": "MultiLineString", "coordinates": [[[-5.936, 36.980], [-5.935, 36.981]]]})
        unsupported = Street.objects.create(name="Calle Real", municipality="Jerez de la Frontera")
        response = self.client.get(reverse("task_create"))
        self.assertContains(response, 'id="street-municipality"')
        self.assertContains(response, CABEZAS)
        self.assertEqual(set(response.context["form"].fields["streets"].queryset.values_list("pk", flat=True)), {arcos.pk, cabezas.pk})
        feature = response.context["street_geojson"]["features"][0]
        self.assertEqual(feature["properties"]["municipality"], CABEZAS)
        data = {"task_type": "street_sweep", "streets": [cabezas.pk], "schedule_date": "2026-12-10", "start_time": "09:00", "end_time": "10:00", "repeat_days": "1", "assigned_to": user.pk, "priority": "medium", "status": "pending"}
        self.assertRedirects(self.client.post(reverse("task_create"), data), reverse("task_list"))
        task = Task.objects.get()
        self.assertEqual(list(task.streets.all()), [cabezas])
        response = self.client.get(reverse("task_update", args=[task.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context["form"]["streets"].value()), [cabezas.pk])
        self.assertContains(self.client.get(reverse("task_detail", args=[task.pk])), CABEZAS)
        data["streets"] = [unsupported.pk]
        response = self.client.post(reverse("task_update", args=[task.pk]), data)
        self.assertIn("streets", response.context["form"].errors)
        self.assertEqual(list(task.streets.all()), [cabezas])
