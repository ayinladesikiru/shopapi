from django.db import transaction
from rest_framework import serializers

from accounts.models import Address
from catalog.models import Product, Cart, Inventory
from .models import Order, OrderItem


class ProductSerializer(serializers.ModelSerializer):
    class Meta:
        model = Product
        fields = ['id', 'title', 'description']


class OrderItemSerializer(serializers.ModelSerializer):
    product = ProductSerializer(read_only=True)

    class Meta:
        model = OrderItem
        fields = ['id', 'product', 'quantity', 'price']
        read_only_fields = fields


class OrderSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True, read_only=True)

    class Meta:
        model = Order
        fields = ['id', 'created_at', 'status', 'total', 'shipping_address', 'items']
        read_only_fields = fields


class UpdateOrderStatusSerializer(serializers.ModelSerializer):
    """Staff-only: move an order to its next status."""

    ALLOWED_TRANSITIONS = {
        Order.Status.PENDING: {Order.Status.PAID, Order.Status.CANCELLED},
        Order.Status.PAID: {Order.Status.SHIPPED, Order.Status.CANCELLED},
        Order.Status.SHIPPED: set(),
        Order.Status.CANCELLED: set(),
    }

    class Meta:
        model = Order
        fields = ['status']

    def validate_status(self, value):
        current = self.instance.status
        if value != current and value not in self.ALLOWED_TRANSITIONS[current]:
            raise serializers.ValidationError(f"Cannot change status from '{current}' to '{value}'.")
        return value


class CreateOrderSerializer(serializers.Serializer):
    cart_id = serializers.UUIDField()
    address_id = serializers.IntegerField()

    def validate_address_id(self, value):
        user = self.context['request'].user
        if not Address.objects.filter(pk=value, user=user).exists():
            raise serializers.ValidationError("Address not found.")
        return value

    @transaction.atomic
    def save(self, **kwargs):
        user = self.context['request'].user
        cart_id = self.validated_data['cart_id']

        # Lock the cart row so a duplicate request waits here and then finds the cart gone.
        cart = Cart.objects.select_for_update().filter(cart_id=cart_id).first()
        if cart is None:
            raise serializers.ValidationError({'cart_id': "Cart not found."})

        items = list(cart.items.select_related('product'))
        if not items:
            raise serializers.ValidationError({'cart_id': "Cart is empty."})

        product_ids = [item.product_id for item in items]
        stock = {
            inv.product_id: inv
            for inv in Inventory.objects.select_for_update().filter(product_id__in=product_ids)
        }

        for item in items:
            if not item.product.is_active:
                raise serializers.ValidationError(f"{item.product.title} is no longer available.")
            inventory = stock.get(item.product_id)
            if inventory is None or inventory.available < item.quantity:
                raise serializers.ValidationError(f"Not enough stock for {item.product.title}.")

        for item in items:
            inventory = stock[item.product_id]
            inventory.quantity_reserved += item.quantity
            inventory.save(update_fields=['quantity_reserved', 'updated_at'])

        address = Address.objects.get(pk=self.validated_data['address_id'], user=user)
        order = Order.objects.create(
            user=user,
            total=sum(item.product.price * item.quantity for item in items),
            # Snapshot the address so later edits don't change past orders.
            shipping_address={
                'recipient_name': address.recipient_name,
                'phone': address.phone,
                'line1': address.line1,
                'line2': address.line2,
                'city': address.city,
                'state': address.state,
                'country': address.country,
                'postal_code': address.postal_code,
            },
        )

        OrderItem.objects.bulk_create([
            OrderItem(order=order, product=item.product, quantity=item.quantity, price=item.product.price)
            for item in items
        ])

        cart.delete()
        return order
