import unittest

from app.exceptions import ValidationError
from app.models import create_user_instance


class TariffTests(unittest.TestCase):
    def test_regular_limit(self):
        user = create_user_instance(None, "Иван", "regular")
        self.assertEqual(user.max_rentals, 1)

    def test_vip_limit(self):
        user = create_user_instance(None, "Анна", "vip")
        self.assertEqual(user.max_rentals, 3)

    def test_unknown_tariff(self):
        with self.assertRaises(ValidationError):
            create_user_instance(None, "Иван", "unknown")
