from decimal import Decimal

from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import User, Address
from catalog.models import Category, Product, Inventory, Cart, CartItem
from .models import Order, OrderItem


class OrderTestBase(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='ada', email='ada@example.com', phone='08000000001', password='pass12345'
        )
        self.other = User.objects.create_user(
            username='bob', email='bob@example.com', phone='08000000002', password='pass12345'
        )
        self.staff = User.objects.create_user(
            username='admin', email='admin@example.com', phone='08000000003',
            password='pass12345', is_staff=True,
        )
        self.address = Address.objects.create(
            user=self.user, recipient_name='Ada', phone='08000000001',
            line1='1 Main St', city='Lagos', state='Lagos', is_default=True,
        )
        category = Category.objects.create(name='Books', slug='books')
        self.product = Product.objects.create(
            category=category, title='Django Book', price=Decimal('10.00'), sku='BK-1'
        )
        self.inventory = Inventory.objects.create(product=self.product, quantity_on_hand=5)
        self.cart = Cart.objects.create()
        CartItem.objects.create(cart=self.cart, product=self.product, quantity=2)

    def checkout(self, **overrides):
        payload = {'cart_id': str(self.cart.cart_id), 'address_id': self.address.pk, **overrides}
        return self.client.post('/api/v1/orders/', payload, format='json')

    def make_order(self, user=None, status_=Order.Status.PENDING):
        order = Order.objects.create(user=user or self.user, status=status_, total=Decimal('20.00'))
        OrderItem.objects.create(order=order, product=self.product, quantity=2, price=Decimal('10.00'))
        return order


class CreateOrderTests(OrderTestBase):
    def setUp(self):
        super().setUp()
        self.client.force_authenticate(self.user)

    def test_checkout_creates_order_with_total_address_and_reserves_stock(self):
        response = self.checkout()

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        order = Order.objects.get(pk=response.data['id'])
        self.assertEqual(order.user, self.user)
        self.assertEqual(order.total, Decimal('20.00'))
        self.assertEqual(order.shipping_address['city'], 'Lagos')
        self.assertEqual(order.items.count(), 1)
        self.inventory.refresh_from_db()
        self.assertEqual(self.inventory.quantity_reserved, 2)
        self.assertFalse(Cart.objects.filter(pk=self.cart.pk).exists())

    def test_second_checkout_of_same_cart_fails(self):
        self.checkout()
        response = self.checkout()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Order.objects.count(), 1)

    def test_unknown_cart_returns_400(self):
        response = self.checkout(cart_id='00000000-0000-0000-0000-000000000000')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_empty_cart_is_rejected(self):
        self.cart.items.all().delete()
        response = self.checkout()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Order.objects.count(), 0)

    def test_insufficient_stock_is_rejected(self):
        self.inventory.quantity_on_hand = 1
        self.inventory.save()
        response = self.checkout()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Order.objects.count(), 0)
        self.assertTrue(Cart.objects.filter(pk=self.cart.pk).exists())

    def test_inactive_product_is_rejected(self):
        self.product.is_active = False
        self.product.save()
        response = self.checkout()
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_cannot_use_another_users_address(self):
        other_address = Address.objects.create(
            user=self.other, recipient_name='Bob', phone='08000000002',
            line1='2 Side St', city='Abuja', state='FCT',
        )
        response = self.checkout(address_id=other_address.pk)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_requires_authentication(self):
        self.client.force_authenticate(None)
        response = self.checkout()
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class OrderAccessTests(OrderTestBase):
    def test_customer_cannot_change_status(self):
        order = self.make_order()
        self.client.force_authenticate(self.user)
        response = self.client.patch(f'/api/v1/orders/{order.pk}/', {'status': 'paid'}, format='json')

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PENDING)

    def test_customer_cannot_delete_order(self):
        order = self.make_order()
        self.client.force_authenticate(self.user)
        response = self.client.delete(f'/api/v1/orders/{order.pk}/')

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(Order.objects.filter(pk=order.pk).exists())

    def test_put_is_not_allowed(self):
        order = self.make_order()
        self.client.force_authenticate(self.staff)
        response = self.client.put(f'/api/v1/orders/{order.pk}/', {'status': 'paid'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    def test_customer_cannot_see_other_users_order(self):
        order = self.make_order(user=self.other)
        self.client.force_authenticate(self.user)

        self.assertEqual(self.client.get(f'/api/v1/orders/{order.pk}/').status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.get('/api/v1/orders/').data['count'], 0)

    def test_staff_can_move_status_forward_but_not_backward(self):
        order = self.make_order(status_=Order.Status.SHIPPED)
        self.client.force_authenticate(self.staff)
        response = self.client.patch(f'/api/v1/orders/{order.pk}/', {'status': 'pending'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        order = self.make_order()
        response = self.client.patch(f'/api/v1/orders/{order.pk}/', {'status': 'paid'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['status'], 'paid')


class CancelOrderTests(OrderTestBase):
    def setUp(self):
        super().setUp()
        self.client.force_authenticate(self.user)

    def test_cancel_pending_order_releases_stock(self):
        order_id = self.checkout().data['id']
        response = self.client.post(f'/api/v1/orders/{order_id}/cancel/')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['status'], 'cancelled')
        self.inventory.refresh_from_db()
        self.assertEqual(self.inventory.quantity_reserved, 0)

    def test_cannot_cancel_paid_order(self):
        order = self.make_order(status_=Order.Status.PAID)
        response = self.client.post(f'/api/v1/orders/{order.pk}/cancel/')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
