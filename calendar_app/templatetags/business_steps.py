from django import template

from calendar_app.models import Appointment, Call, CounterOffer, ProposalAppointment
from contacts.models import Contact
from listings.models import Listing
from news.models import News
from orders.models import Order
from properties.models import Property

register = template.Library()


def describe_step(record):
    match record:
        case Property():
            return "Inmueble creado", ()
        case News():
            return "Noticia", (record.related_property,)
        case Listing():
            return "Encargo", (record.property, record.source_appointment)
        case Contact():
            return "Contacto", ()
        case Order():
            return "Pedido", (record.buyer,)
        case Call():
            return "Llamada", (record.listing or record.news or record.contact,)
        case ProposalAppointment():
            return "Propuesta", (record.source_sale_appointment,)
        case CounterOffer():
            return "Contraoferta", (record.source_acceptance_appointment or record.proposal,)
        case Appointment():
            predecessor = (
                record.source_counteroffer
                or record.source_acceptance_appointment
                or record.purchase_proposal
                or record.source_sale_appointment
            )
            origins = (predecessor,) if predecessor else (
                record.listing or record.news or record.related_property,
                record.order,
            )
            label = (
                "Visita al inmueble" if record.appointment_type == "sale"
                else f"Cita de {record.get_appointment_type_display().lower()}"
            )
            return label, origins


@register.inclusion_tag("partials/business_steps.html")
def business_timeline(current, *origins):
    """Follow saved origins so pending or unrelated steps are never implied."""
    steps = []
    seen = set()

    def add_step(record):
        if not record or not record.pk or record in seen:
            return
        seen.add(record)
        label, parents = describe_step(record)
        for parent in parents:
            add_step(parent)
        steps.append(label)

    for origin in origins:
        add_step(origin)
    if current:
        steps.append(current)
    return {"business_steps": steps}
