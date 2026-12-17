from decimal import Decimal
from uuid import uuid4

from django.conf import settings
from django.db import models
from django.db import transaction
from django.utils import timezone
from django.core.validators import MinValueValidator
from config.comment_audit import AuditedComment
from config.validators import validate_property_image

class Listing(models.Model):

    TYPE_CHOICES = [
        ("sale", "Venta"),
        ("rent", "Alquiler"),
    ]

    STATUS_CHOICES = [
        ("active", "Activo"),
        ("cancelled", "Cancelado"),
        ("sold", "Vendido"),
        ("rented", "Alquilado"),
    ]

    WORKFLOW_STATUS_CHOICES = [
        ("active", "Activo"),
        ("follow_up_appointment", "Seguimiento programado"),
        ("sale_appointment", "Visita programada"),
        ("proposal_appointment", "Cita de propuesta programada"),
        ("proposal", "Propuesta recibida"),
        ("acceptance_appointment", "Aceptación programada"),
        ("counteroffer", "Contraoferta recibida"),
        ("contract_appointment", "Contrato programado"),
        ("signing_appointment", "Escrituración programada"),
        ("closed", "Cerrado"),
    ]

    property = models.ForeignKey(
        "properties.Property",
        on_delete=models.CASCADE,
        related_name="listings"
    )

    listing_type = models.CharField(
        max_length=10,
        choices=TYPE_CHOICES
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="active"
    )

    workflow_status = models.CharField(
        max_length=30,
        choices=WORKFLOW_STATUS_CHOICES,
        default="active",
        verbose_name="Estado del proceso",
    )

    owner_price = models.DecimalField(
        max_digits=12,
        decimal_places=2
    )

    agency_price = models.DecimalField(
        max_digits=12,
        decimal_places=2
    )

    agreed_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
        verbose_name="Precio acordado (€)",
    )

    price_diference = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True
    )

    is_exclusive = models.BooleanField(
        default=False
    )

    start_date = models.DateField(
        default=timezone.now
    )

    end_date = models.DateField(
        null=True,
        blank=True
    )

    commission_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
        verbose_name="Comisión acordada (€)",
    )

    owner = models.ForeignKey(
        "contacts.Contact",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="listings",
    )

    source_appointment = models.ForeignKey(
        "calendar_app.Appointment",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="generated_listing"
    )

    agent = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        indexes = [
            models.Index(fields=["agent", "status", "end_date"], name="listing_agent_status_end"),
            models.Index(fields=["status", "workflow_status"], name="listing_status_workflow"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_date__isnull=True)
                | models.Q(end_date__gte=models.F("start_date")),
                name="listing_end_after_start",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(owner_price__gte=0)
                    & models.Q(agency_price__gte=0)
                    & models.Q(agreed_price__gt=0)
                    & (models.Q(commission_amount__isnull=True) | models.Q(commission_amount__gte=0))
                ),
                name="listing_valid_amounts",
            ),
        ]

    def __str__(self):
        return f"{self.property} - {self.get_listing_type_display()}"

    def save(self, *args, **kwargs):
        previous_property_id = None
        if self.pk:
            previous_property_id = Listing.objects.filter(pk=self.pk).values_list(
                "property_id",
                flat=True,
            ).first()

        with transaction.atomic():
            result = super().save(*args, **kwargs)
            property_ids = {
                property_id
                for property_id in [previous_property_id, self.property_id]
                if property_id
            }
            for property_obj in self.property.__class__.objects.filter(
                pk__in=property_ids,
            ):
                property_obj.sync_status()
            return result

    def delete(self, *args, **kwargs):
        property_obj = self.property
        with transaction.atomic():
            result = super().delete(*args, **kwargs)
            property_obj.sync_status()
            return result


def public_image_path(instance, filename):
    return f"public-listings/{uuid4().hex}.jpg"


def validate_public_image(image):
    try:
        validate_property_image(image)
    finally:
        if getattr(image, "_committed", False):
            image.close()


def available_listings():
    today = timezone.localdate()
    return Listing.objects.filter(
        status="active", start_date__lte=today, property__is_archived=False,
    ).exclude(workflow_status="closed").exclude(
        property__status__in=("sold", "rented"),
    ).filter(models.Q(end_date__isnull=True) | models.Q(end_date__gte=today))


class WebPublication(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    listing = models.OneToOneField(Listing, on_delete=models.CASCADE)
    title = models.CharField("Título público", max_length=140)
    description = models.TextField("Descripción pública", max_length=5000)
    price = models.DecimalField("Precio público (€)", max_digits=12, decimal_places=2,
                                validators=[MinValueValidator(Decimal("0.01"))])
    city = models.CharField("Localidad pública", max_length=100)
    area_name = models.CharField("Zona aproximada", max_length=100, blank=True)
    cover = models.ImageField("Foto de portada", upload_to=public_image_path,
                              validators=[validate_public_image], blank=True)
    featured = models.BooleanField("Destacar en la portada", default=False)
    is_published = models.BooleanField("Publicar en la web", default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(price__gt=0), name="web_public_price_positive")]

    @property
    def reference(self):
        return f"SG-{self.pk.hex[:8].upper()}"

    @classmethod
    def visible(cls):
        return cls.objects.filter(is_published=True, listing__in=available_listings()).exclude(cover="").exclude(title="").exclude(description="").exclude(city="")


class WebPublicationPhoto(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    publication = models.ForeignKey(WebPublication, on_delete=models.CASCADE, related_name="photos")
    image = models.ImageField("Fotografía", upload_to=public_image_path, validators=[validate_public_image])
    caption = models.CharField("Texto alternativo", max_length=160, blank=True)

    class Meta:
        ordering = ["id"]


class WebInquiry(models.Model):
    class Interest(models.TextChoices):
        BUY = "buy", "Comprar"
        RENT = "rent", "Alquilar"
        SELL = "sell", "Vender un inmueble"
        OWNER = "owner", "Alquilar mi inmueble"
        VISIT = "visit", "Visitar un inmueble"
        INHERITANCE = "inheritance", "Tramitar una herencia"
        FINANCE = "finance", "Asesoramiento financiero"

    class Status(models.TextChoices):
        NEW = "new", "Nueva"
        CONTACTED = "contacted", "Contactada"
        CLOSED = "closed", "Cerrada"

    id = models.UUIDField(primary_key=True, editable=False)
    publication_reference = models.CharField(max_length=16, blank=True, db_index=True)
    name = models.CharField(max_length=100)
    email = models.EmailField()
    phone = models.CharField(max_length=25, blank=True)
    interest = models.CharField(max_length=12, choices=Interest)
    message = models.TextField(max_length=3000)
    privacy_version = models.CharField(max_length=64)
    status = models.CharField(max_length=12, choices=Status, default=Status.NEW)
    assigned_agent = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
    )
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-received_at", "id"]


class ListingComment(AuditedComment):
    listing = models.ForeignKey(
        Listing,
        on_delete=models.CASCADE,
        related_name="comments",
    )
    user = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="listing_comments",
    )
    text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Comentario del encargo {self.listing_id}"
