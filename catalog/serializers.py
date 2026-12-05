from django.template.defaultfilters import title
from rest_framework import serializers
from .models import Product, Category, Cart, CartItem, Review


class ProductSerializer(serializers.ModelSerializer):
    class Meta:
        model = Product
        fields = ['id', 'title', 'price', 'description', 'sku']


class ProductReviewSerializer(serializers.ModelSerializer):
    class Meta:
        model = Review
        read_only_fields = ['product', 'user']
        fields = ['rating', 'comment', 'product', 'user']


    def create(self, validated_data):
        product_id = self.context['product']
        user = self.context['user']
        return Review.objects.create(user=user, product_id=product_id, **validated_data)


class CategorySerializer(serializers.ModelSerializer):
    products = ProductSerializer(many=True)

    class Meta:
        model = Category
        fields = ['id', 'name', 'products']


class CartItemSerializer(serializers.ModelSerializer):
    product = ProductSerializer()
    total = serializers.SerializerMethodField()
    class Meta:
        model = CartItem
        fields = ['product', 'quantity', 'total']

    def get_total(self, item: CartItem):
        return item.product.price * item.quantity


class CartSerializer(serializers.ModelSerializer):
    cart_id = serializers.UUIDField(read_only=True)
    items = CartItemSerializer(many=True, read_only=True)
    total_price = serializers.SerializerMethodField()

    class Meta:
        model = Cart
        fields = ['cart_id', 'items', 'total_price']

    def get_total_price(self, cart: Cart):
        return sum(item.product.price * item.quantity for item in cart.items.all())


class AddCartItemSerializer(serializers.ModelSerializer):
    product_id = serializers.IntegerField()
    class Meta:
        model = CartItem
        fields = ['id', 'product_id', 'quantity']

    def validate_product_id(self, value):
        if not Product.objects.filter(id=value).exists():
            raise serializers.ValidationError("Product does not exist")
        return value

    def save(self, **kwargs):
        cart_id = self.context['cart_id']
        product_id = self.validated_data['product_id']
        quantity = self.validated_data.get('quantity', 1)

        try:
            cart_item = CartItem.objects.get(cart_id=cart_id, product_id=product_id)
            cart_item.quantity += quantity
            cart_item.save()
            self.instance = cart_item
        except CartItem.DoesNotExist:
            self.instance = CartItem.objects.create(cart_id=cart_id, **self.validated_data)
            return self.instance


class UpdateCartItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = CartItem
        fields = ['quantity']


