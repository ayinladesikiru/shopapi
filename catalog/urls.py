from django.urls import path, include
from .views import ProductViewSet, get_product_by_category, CartViewSet, ReviewViewSet, CartItemViewSet
from rest_framework_nested import routers

router = routers.DefaultRouter()

router.register('products', ProductViewSet, basename='products')
router.register('carts', CartViewSet, basename='carts')

product_router = routers.NestedDefaultRouter(router, 'products', lookup='product')
product_router.register('reviews', ReviewViewSet, basename='product-reviews')

cart_router = routers.NestedDefaultRouter(router, 'carts', lookup='cart')
cart_router.register('items', CartItemViewSet, basename='cart-items')


urlpatterns = [
    path('', include(router.urls)),
    path('', include(product_router.urls)),
    path('', include(cart_router.urls)),
    path('categories/<slug:slug>/', get_product_by_category, name='product_list_by_category'),
]

# urlpatterns += router.urls

