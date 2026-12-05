from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import User
from .models import Category, Product, Review


class CatalogTestData(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.phones = Category.objects.create(name='Phones', slug='phones')
        cls.laptops = Category.objects.create(name='Laptops', slug='laptops')

        cls.phone_a = Product.objects.create(
            category=cls.phones, title='Phone A', price='199.99', sku='PH-A',
        )
        cls.phone_b = Product.objects.create(
            category=cls.phones, title='Phone B', price='299.99', sku='PH-B',
        )
        cls.old_phone = Product.objects.create(
            category=cls.phones, title='Old Phone', price='49.99', sku='PH-OLD', is_active=False,
        )
        cls.laptop = Product.objects.create(
            category=cls.laptops, title='Laptop X', price='999.00', sku='LP-X',
        )


class ProductListViewTests(CatalogTestData):
    url = reverse('products-list')

    def test_list_is_public(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_only_active_products_returned(self):
        response = self.client.get(self.url)

        titles = {item['title'] for item in response.data}
        self.assertEqual(titles, {'Phone A', 'Phone B', 'Laptop X'})
        self.assertNotIn('Old Phone', titles)

    def test_product_fields(self):
        response = self.client.get(self.url)

        for item in response.data:
            self.assertEqual(set(item.keys()), {'id', 'title', 'price', 'description', 'sku'})

    def test_empty_list_when_no_products(self):
        Product.objects.all().delete()

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data, [])


class CategoryProductsViewTests(CatalogTestData):
    def get_url(self, slug):
        return reverse('product_list_by_category', args=[slug])

    def test_category_is_public(self):
        response = self.client.get(self.get_url('phones'))

        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_returns_category_details(self):
        response = self.client.get(self.get_url('phones'))

        self.assertEqual(response.data['id'], self.phones.id)
        self.assertEqual(response.data['name'], 'Phones')
        self.assertIsInstance(response.data['products'], list)

    def test_only_products_from_category_returned(self):
        response = self.client.get(self.get_url('phones'))

        titles = {item['title'] for item in response.data['products']}
        self.assertIn('Phone A', titles)
        self.assertIn('Phone B', titles)
        self.assertNotIn('Laptop X', titles)

    def test_unknown_slug_returns_404(self):
        response = self.client.get(self.get_url('does-not-exist'))

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)


class ReviewTests(CatalogTestData):
    def setUp(self):
        self.author = User.objects.create_user(
            username='ada', email='ada@example.com', phone='08000000001', password='pass12345'
        )
        self.other = User.objects.create_user(
            username='bob', email='bob@example.com', phone='08000000002', password='pass12345'
        )
        self.staff = User.objects.create_user(
            username='admin', email='admin@example.com', phone='08000000003',
            password='pass12345', is_staff=True,
        )
        self.review = Review.objects.create(
            product=self.phone_a, user=self.author, rating=4, comment='Good phone',
        )

    def list_url(self, product_pk):
        return reverse('product-reviews-list', kwargs={'product_pk': product_pk})

    def detail_url(self):
        return reverse('product-reviews-detail', kwargs={'product_pk': self.phone_a.pk, 'pk': self.review.pk})

    def test_anyone_can_read_reviews(self):
        response = self.client.get(self.list_url(self.phone_a.pk))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)

    def test_logged_in_user_can_create_review(self):
        self.client.force_authenticate(self.other)
        response = self.client.post(self.list_url(self.phone_a.pk), {'rating': 5, 'comment': 'Great'}, format='json')

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        review = Review.objects.get(comment='Great')
        self.assertEqual(review.user, self.other)
        self.assertEqual(review.product, self.phone_a)

    def test_anonymous_user_cannot_create_review(self):
        response = self.client.post(self.list_url(self.phone_a.pk), {'rating': 5, 'comment': 'Great'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_review_for_missing_product_returns_404(self):
        self.client.force_authenticate(self.author)

        create = self.client.post(self.list_url(999999), {'rating': 5, 'comment': 'Great'}, format='json')
        listing = self.client.get(self.list_url(999999))
        non_numeric = self.client.get(self.list_url('abc'))

        self.assertEqual(create.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(listing.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(non_numeric.status_code, status.HTTP_404_NOT_FOUND)

    def test_other_user_cannot_edit_or_delete_review(self):
        self.client.force_authenticate(self.other)

        patch = self.client.patch(self.detail_url(), {'comment': 'Hacked'}, format='json')
        delete = self.client.delete(self.detail_url())

        self.assertEqual(patch.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(delete.status_code, status.HTTP_403_FORBIDDEN)
        self.review.refresh_from_db()
        self.assertEqual(self.review.comment, 'Good phone')

    def test_author_can_edit_and_delete_review(self):
        self.client.force_authenticate(self.author)

        patch = self.client.patch(self.detail_url(), {'comment': 'Updated'}, format='json')
        self.assertEqual(patch.status_code, status.HTTP_200_OK)
        self.review.refresh_from_db()
        self.assertEqual(self.review.comment, 'Updated')

        delete = self.client.delete(self.detail_url())
        self.assertEqual(delete.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Review.objects.filter(pk=self.review.pk).exists())

    def test_staff_can_delete_any_review(self):
        self.client.force_authenticate(self.staff)
        response = self.client.delete(self.detail_url())
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
