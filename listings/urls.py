from django.urls import path
from . import views
from .web_catalog import edit_publication, preview_image, publication_list
from .web_inquiries import inquiry_detail, inquiry_list

urlpatterns = [
    path("anuncios/", publication_list, name="listing_web_publications"),
    path("anuncios/consultas/", inquiry_list, name="listing_web_inquiries"),
    path("anuncios/consultas/<uuid:pk>/", inquiry_detail, name="listing_web_inquiry_detail"),
    path("<int:listing_id>/web/", edit_publication, name="listing_web_publication"),
    path("web-preview/<uuid:publication_id>/", preview_image, name="listing_web_cover_preview"),
    path("web-preview/<uuid:publication_id>/<uuid:photo_id>/", preview_image, name="listing_web_photo_preview"),

    path(
        "",
        views.listing_list,
        name="listing_list"
    ),

    path(
        "<int:listing_id>/",
        views.listing_detail,
        name="listing_detail"
    ),
    path(
        "<int:listing_id>/edit/",
        views.listing_update,
        name="listing_update",
    ),

    path(
        "create/<int:appointment_id>/",
        views.create_listing_from_appointment,
        name="create_listing"
    ),
    path(
        "<int:listing_id>/comment/",
        views.listing_add_comment,
        name="listing_add_comment"
    ),

]
