from django.http import JsonResponse
from django.shortcuts import render


def dashboard(request):
    return render(request, "exchange/dashboard.html")


def health(request):
    return JsonResponse({"status": "ok", "app": "Resource Exchange"})
