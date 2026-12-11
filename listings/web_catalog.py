from io import BytesIO

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import UploadedFile, SimpleUploadedFile
from django.db import transaction
from django.db.models import Case, Count, Exists, OuterRef, Q, Value, When
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe
from PIL import Image, ImageOps

from config.pagination import paginate
from config.validators import validate_property_image
from users.permissions import can_manage_office
from .models import Listing, WebPublication, WebPublicationPhoto, available_listings


def public_jpeg(upload):
    if not isinstance(upload, UploadedFile):
        return upload
    validate_property_image(upload)
    try:
        with Image.open(upload) as source:
            photo = ImageOps.exif_transpose(source)
            photo.thumbnail((1920, 1920))
            # Encode only the pixels. Original metadata and GPS are not copied.
            output = BytesIO()
            photo.convert("RGB").save(output, "JPEG", quality=88)
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ValidationError("No se pudo preparar la fotografía para la web.") from exc
    return SimpleUploadedFile("foto-publica.jpg", output.getvalue(), "image/jpeg")


class PublicationForm(forms.ModelForm):
    class Meta:
        model = WebPublication
        fields = ("title", "description", "price", "city", "area_name", "cover", "featured", "is_published")
        widgets = {"description": forms.Textarea(attrs={"rows": 5}), "cover": forms.FileInput}

    def clean_cover(self):
        return public_jpeg(self.cleaned_data.get("cover"))

    def clean(self):
        data = super().clean()
        if data.get("is_published"):
            if not data.get("cover"):
                self.add_error("cover", "Añade una foto de portada antes de publicar.")
            if not available_listings().filter(pk=self.instance.listing_id).exists():
                self.add_error("is_published", "Solo puedes publicar encargos activos y vigentes de inmuebles disponibles.")
        return data


class PhotoForm(forms.ModelForm):
    class Meta:
        widgets = {"image": forms.FileInput}

    def clean_image(self):
        return public_jpeg(self.cleaned_data.get("image"))


PhotoFormSet = forms.inlineformset_factory(
    WebPublication, WebPublicationPhoto, form=PhotoForm, fields=("image", "caption"),
    extra=2, max_num=12, validate_max=True, absolute_max=24,
)


PUBLICATION_FILTERS = {
    "all": "Todos",
    "published": "Publicados",
    "draft": "Borradores",
    "missing": "Sin anuncio",
    "unavailable": "No visibles",
}


@login_required
@never_cache
@require_safe
def publication_list(request):
    if not can_manage_office(request.user):
        raise PermissionDenied

    published = WebPublication.visible().filter(listing_id=OuterRef("pk"))
    listings = Listing.objects.filter(
        Q(webpublication__isnull=False) | Q(pk__in=available_listings())
    ).annotate(
        publication_status=Case(
            When(Exists(published), then=Value("published")),
            When(webpublication__isnull=True, then=Value("missing")),
            When(webpublication__is_published=True, then=Value("unavailable")),
            default=Value("draft"),
        ),
    )
    search = request.GET.get("search", "").strip()[:200]
    if search:
        listings = listings.filter(
            Q(webpublication__title__icontains=search)
            | Q(property__street__icontains=search)
            | Q(property__city__icontains=search)
        )
    selected = request.GET.get("status", "all")
    if selected not in PUBLICATION_FILTERS:
        selected = "all"
    counts = {
        row["publication_status"]: row["total"]
        for row in listings.order_by().values("publication_status").annotate(total=Count("pk"))
    }
    counts["all"] = sum(counts.values())
    filters = [(status, label, counts.get(status, 0)) for status, label in PUBLICATION_FILTERS.items()]
    if selected != "all":
        listings = listings.filter(publication_status=selected)
    page_obj = paginate(request, listings.select_related("property", "webpublication").order_by("-created_at", "-pk"))
    return render(request, "listings/web_publications.html", {
        "page_obj": page_obj,
        "publication_filters": filters,
        "selected_status": selected,
        "search": search,
    })


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def edit_publication(request, listing_id):
    if not can_manage_office(request.user):
        raise PermissionDenied
    with transaction.atomic():
        listings = Listing.objects.select_for_update() if request.method == "POST" else Listing.objects.all()
        listing = get_object_or_404(listings, pk=listing_id)
        saved = WebPublication.objects.filter(listing=listing).first()
        publication = saved or WebPublication(listing=listing, city=listing.property.city)
        was_published = bool(saved and saved.is_published)
        visible_online = was_published and WebPublication.visible().filter(pk=saved.pk).exists()
        if request.method == "POST" and request.POST.get("action") == "withdraw":
            if saved:
                WebPublication.objects.filter(pk=saved.pk).update(is_published=False)
            messages.success(request, "Anuncio retirado de la web.")
            return redirect("listing_detail", listing_id=listing.pk)
        args = (request.POST, request.FILES) if request.method == "POST" else ()
        form = PublicationForm(*args, instance=publication)
        photos = PhotoFormSet(*args, instance=publication, prefix="photos")
        if request.method == "POST":
            form_valid, photos_valid = form.is_valid(), photos.is_valid()
            if form_valid and photos_valid:
                form.save()
                photos.save()
                messages.success(request, "Anuncio publicado." if publication.is_published else "Borrador guardado.")
                return redirect("listing_detail", listing_id=listing.pk)
    return render(request, "listings/web_publication.html", {
        "form": form, "photos": photos, "listing": listing, "saved": saved,
        "was_published": was_published, "visible_online": visible_online,
    })


@require_safe
@never_cache
def catalog(request):
    publications = list(WebPublication.visible().select_related("listing__property").prefetch_related("photos")
                        .order_by("-featured", "-created_at", "id")[:501])
    if len(publications) > 500:
        return JsonResponse({"error": "catalog_limit"}, status=503)
    return JsonResponse({"version": 1, "publications": [public_data(item) for item in publications]})


def public_data(item):
    property_obj = item.listing.property
    return {
        "id": str(item.pk), "title": item.title, "description": item.description,
        "city": item.city, "area_name": item.area_name, "price": str(item.price),
        "operation": item.listing.listing_type, "property_type": property_obj.property_type,
        "bedrooms": property_obj.bedrooms, "bathrooms": property_obj.bathrooms,
        "area": property_obj.area, "cover": reverse("public_catalog_cover", args=[item.pk]),
        "photos": [{"caption": photo.caption, "url": reverse("public_catalog_photo", args=[item.pk, photo.pk])}
                   for photo in item.photos.all()],
    }


def image_response(image):
    if not image:
        raise Http404
    try:
        response = FileResponse(image.open("rb"), content_type="image/jpeg")
    except (FileNotFoundError, OSError) as exc:
        raise Http404 from exc
    response["Cache-Control"] = "no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@require_safe
@never_cache
def public_catalog_image(request, publication_id, photo_id=None):
    item = get_object_or_404(WebPublication.visible(), pk=publication_id)
    image = get_object_or_404(item.photos.all(), pk=photo_id).image if photo_id else item.cover
    return image_response(image)


@login_required
@require_safe
@never_cache
def preview_image(request, publication_id, photo_id=None):
    if not can_manage_office(request.user):
        raise PermissionDenied
    item = get_object_or_404(WebPublication, pk=publication_id)
    image = get_object_or_404(item.photos.all(), pk=photo_id).image if photo_id else item.cover
    return image_response(image)
