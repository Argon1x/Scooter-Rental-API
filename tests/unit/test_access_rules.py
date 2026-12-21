import unittest

from app.dependencies import get_admin, require_own_user
from app.exceptions import ForbiddenError
from app.models import UserModel


class AccessRuleTests(unittest.TestCase):
    def test_owner_can_read_own_profile(self):
        require_own_user(UserModel(id=1, role="user"), 1)

    def test_another_profile_requires_admin(self):
        with self.assertRaises(ForbiddenError):
            require_own_user(UserModel(id=1, role="user"), 2)
        require_own_user(UserModel(id=1, role="admin"), 2)

    def test_fleet_management_requires_admin(self):
        with self.assertRaises(ForbiddenError):
            get_admin(UserModel(id=1, role="user"))
        admin = UserModel(id=2, role="admin")
        self.assertIs(get_admin(admin), admin)
