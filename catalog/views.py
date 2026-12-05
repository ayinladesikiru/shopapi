from rest_framework.mixins import CreateModelMixin, RetrieveModelMixin
from rest_framework.permissions import AllowAny, IsAdminUser, IsAuthenticated, SAFE_METHODS
from rest_framework.generics import get_object_or_404 as drf_get_object_or_404
from rest_framework.response import Response
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from django.shortcuts import get_object_or_404
from rest_framework.viewsets import ModelViewSet, GenericViewSet

from .serializers import ProductSerializer, CategorySerializer, CartSerializer, ProductReviewSerializer, \
    CartItemSerializer, AddCartItemSerializer, UpdateCartItemSerializer
from .models import Product, Category, Cart, Review, CartItem
from .permissions import IsReviewAuthorOrStaff


class ProductViewSet(ModelViewSet):
    queryset = Product.objects.all().filter(is_active=True)
    serializer_class = ProductSerializer

    def get_permissions(self):
        if self.request.method in ['GET', 'HEAD', 'OPTIONS']:
            return [AllowAny()]
        return [IsAdminUser()]



@api_view(['GET'])
@permission_classes([AllowAny])
def get_product_by_category(request, slug):
    category = get_object_or_404(Category, slug=slug)
    serializer = CategorySerializer(category)
    return Response(serializer.data, status=status.HTTP_200_OK)


class CartViewSet(CreateModelMixin, RetrieveModelMixin, GenericViewSet):
    queryset = Cart.objects.prefetch_related("items__product").all()
    serializer_class = CartSerializer
    permission_classes = [AllowAny]


class ReviewViewSet(ModelViewSet):
    serializer_class = ProductReviewSerializer

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        # 404 for a missing or non-numeric product id, instead of a database error.
        self.product = drf_get_object_or_404(Product, pk=self.kwargs['product_pk'])

    def get_queryset(self):
        return Review.objects.filter(product_id=self.kwargs['product_pk'])

    def get_permissions(self):
        if self.request.method in SAFE_METHODS:
            return [AllowAny()]
        return [IsAuthenticated(), IsReviewAuthorOrStaff()]

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context['user'] = self.request.user
        context['product'] = self.product.pk
        return context


class CartItemViewSet(ModelViewSet):
    http_method_names = ['get', 'post', 'patch', 'delete']

    permission_classes = [AllowAny]

    def get_serializer_class(self):
        if self.request.method == 'POST':
            return AddCartItemSerializer
        elif self.request.method == 'PATCH':
            return UpdateCartItemSerializer
        return CartItemSerializer

    def get_queryset(self):
        return CartItem.objects \
                    .filter(cart_id=self.kwargs['cart_pk']) \
                    .select_related('product')

    def get_serializer_context(self):
        return {'cart_id': self.kwargs['cart_pk']}





