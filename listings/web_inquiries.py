import json

from django import forms
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.crypto import constant_time_compare
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from config.pagination import paginate
from users.permissions import assignable_agents, can_manage_office, scope_to_user

from .models import WebInquiry


class IncomingInquiryForm(forms.Form):
    submission_id = forms.UUIDField()
    name = forms.CharField(max_length=100)
    email = forms.EmailField()
    phone = forms.CharField(required=False, max_length=25)
    interest = forms.ChoiceField(choices=WebInquiry.Interest.choices)
    message = forms.CharField(max_length=3000)
    publication_reference = forms.RegexField(r"\ASG-[0-9A-F]{8}\Z", max_length=16, required=False)
    privacy_version = forms.RegexField(r"\A[0-9a-f]{64}\Z", max_length=64)


class InquiryReviewForm(forms.ModelForm):
    class Meta:
        model = WebInquiry
        fields = ["status", "assigned_agent"]
        labels = {"status": "Estado", "assigned_agent": "Responsable"}
        widgets = {
            field: forms.Select(attrs={"class": "w-full rounded-xl border border-gray-200 bg-white px-3 py-2"})
            for field in ("status", "assigned_agent")
        }

    def __init__(self, *args, can_assign=False, **kwargs):
        super().__init__(*args, **kwargs)
        if can_assign:
            self.fields["assigned_agent"].queryset = assignable_agents(self.instance.assigned_agent)
            self.fields["assigned_agent"].empty_label = "Sin asignar"
        else:
            self.fields.pop("assigned_agent")


@csrf_exempt
@require_POST
@never_cache
def receive_inquiry(request):
    token = settings.CRM_WEB_INQUIRY_TOKEN
    if len(token) < 32 or not constant_time_compare(request.headers.get("Authorization", ""), f"Bearer {token}"):
        return JsonResponse({"error": "unauthorized"}, status=401)
    if request.content_type != "application/json":
        return JsonResponse({"error": "content_type"}, status=415)
    body = request.read(16385)
    if len(body) > 16384:
        return JsonResponse({"error": "payload_too_large"}, status=413)
    try:
        payload = json.loads(body)
    except (ValueError, RecursionError):
        return JsonResponse({"error": "invalid_payload"}, status=400)
    if not isinstance(payload, dict) or any(not isinstance(value, str) for value in payload.values()):
        return JsonResponse({"error": "invalid_payload"}, status=400)
    form = IncomingInquiryForm(payload)
    if not form.is_valid():
        return JsonResponse({"error": "invalid_inquiry"}, status=400)
    fields = form.cleaned_data
    submission_id = fields.pop("submission_id")
    _, created = WebInquiry.objects.get_or_create(pk=submission_id, defaults=fields)
    return JsonResponse({"received": True}, status=201 if created else 200)


@login_required
@require_safe
@never_cache
def inquiry_list(request):
    inquiries = scope_to_user(
        WebInquiry.objects.select_related("assigned_agent"), request.user, assignment_field="assigned_agent",
    )
    reference = request.GET.get("referencia", "").strip().upper()[:16]
    status = request.GET.get("estado", "")
    if reference:
        inquiries = inquiries.filter(publication_reference=reference)
    if status in WebInquiry.Status.values:
        inquiries = inquiries.filter(status=status)
    return render(request, "listings/web_inquiries.html", {
        "page_obj": paginate(request, inquiries),
        "reference": reference,
        "status": status,
        "status_choices": WebInquiry.Status.choices,
    })


@login_required
@require_http_methods(["GET", "POST"])
@never_cache
def inquiry_detail(request, pk):
    inquiries = scope_to_user(
        WebInquiry.objects.select_related("assigned_agent"), request.user, assignment_field="assigned_agent",
    )
    inquiry = get_object_or_404(inquiries, pk=pk)
    form = InquiryReviewForm(
        request.POST if request.method == "POST" else None, instance=inquiry,
        can_assign=can_manage_office(request.user),
    )
    if request.method == "POST" and form.is_valid():
        if form.changed_data:
            changes = {field: form.cleaned_data[field] for field in form.changed_data}
            inquiries.filter(pk=pk).update(**changes)
        return redirect("listing_web_inquiry_detail", pk=pk)
    return render(request, "listings/web_inquiry_detail.html", {"inquiry": inquiry, "form": form})
