from rest_framework.permissions import BasePermission, SAFE_METHODS


class IsReviewAuthorOrStaff(BasePermission):
    """Anyone can read a review; only its author or staff can change or delete it."""

    def has_object_permission(self, request, view, obj):
        if request.method in SAFE_METHODS:
            return True
        return obj.user_id == request.user.id or request.user.is_staff
