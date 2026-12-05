from django.db import transaction
from django.db.models import F
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework.response import Response

from catalog.models import Inventory
from .models import Order
from .serializers import OrderSerializer, CreateOrderSerializer, UpdateOrderStatusSerializer


class OrderPagination(PageNumberPagination):
    page_size = 20


def release_reserved_stock(order):
    for item in order.items.all():
        Inventory.objects.filter(product_id=item.product_id).update(
            quantity_reserved=F('quantity_reserved') - item.quantity
        )


class OrderViewSet(viewsets.ModelViewSet):
    # No PUT: customers can't edit orders, and staff only change status via PATCH.
    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']
    pagination_class = OrderPagination

    def get_permissions(self):
        if self.action in ('partial_update', 'destroy'):
            return [IsAdminUser()]
        return [IsAuthenticated()]

    def get_queryset(self):
        queryset = Order.objects.prefetch_related('items__product')
        user = self.request.user
        if user.is_staff:
            return queryset
        return queryset.filter(user=user)

    def get_serializer_class(self):
        if self.action == 'create':
            return CreateOrderSerializer
        if self.action == 'partial_update':
            return UpdateOrderStatusSerializer
        return OrderSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = serializer.save()
        return Response(OrderSerializer(order).data, status=status.HTTP_201_CREATED)

    @transaction.atomic
    def partial_update(self, request, *args, **kwargs):
        order = self.get_object()
        serializer = self.get_serializer(order, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        was_cancelled = order.status == Order.Status.CANCELLED
        order = serializer.save()
        if order.status == Order.Status.CANCELLED and not was_cancelled:
            release_reserved_stock(order)
        return Response(OrderSerializer(order).data)

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def cancel(self, request, pk=None):
        # Lock the row so two simultaneous cancels can't both release stock.
        order = Order.objects.select_for_update().get(pk=self.get_object().pk)
        if order.status != Order.Status.PENDING:
            return Response(
                {'detail': "Only pending orders can be cancelled."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        order.status = Order.Status.CANCELLED
        order.save(update_fields=['status', 'updated_at'])
        release_reserved_stock(order)
        return Response(OrderSerializer(order).data)
