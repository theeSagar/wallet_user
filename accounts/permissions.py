from rest_framework.permissions import BasePermission

from .models import User


class IsUserRole(BasePermission):
    message = "Only USER accounts can do this."

    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.role == User.ROLE_USER


class IsProviderRole(BasePermission):
    message = "Only PROVIDER accounts can do this."

    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.role == User.ROLE_PROVIDER
