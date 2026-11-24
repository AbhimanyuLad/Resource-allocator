import json
from django.shortcuts import render
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages

from .models import Resource
from .forms import ResourceForm


# Create your views here.

def home(request):
    return HttpResponse("Hello world!")


# 1. Display all resources
# def resource_list(request):
#     resources = Resource.objects.all().order_by('-id')

#     return render(request, 'resources/list.html', {'resources': resources})



# 2. Create a resource
def resource_create(request):

    print("In resource_create view")

    try:
        data = json.loads(request.body)

        resource = Resource.objects.create(
            name=data.get('name'),
            description=data.get('description'),
            unit=data.get('unit'),
            is_active=data.get('is_active', True)
        )

        return JsonResponse({
            'success': True,
            'message': 'Resource created successfully.',
            'resource_id': resource.id
        })

    except json.JSONDecodeError:
        return JsonResponse({
            'success': False,
            'error': 'Invalid JSON data.'
        }, status=400)

    except Exception as e:
        return JsonResponse({
            'success': False,
            'error': str(e)
        }, status=400)





def exchange_upload(request):
    return render(request, "resources/code_exchange.html")


