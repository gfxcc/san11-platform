import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.protos import san11_platform_pb2 as pb
from core.errors.exceptions import NotFound, PermissionDenied, Unauthenticated
from core.models.base import FieldMask, ListOptions
from core.time_util import get_now
from handlers.activity_handler import ActivityHandler
from handlers.binary_handler import BinaryHandler
from handlers.notification_handler import NotificationHandler
from handlers.package_handler import PackageHandler
from handlers.subscription_handler import SubscriptionHandler
from handlers.thread_handler import ThreadHandler
from models.model_package import ModelPackage


def context(user_id=None, admin=False):
    user = SimpleNamespace(name=f'users/{user_id}', user_id=user_id,
                           is_admin=lambda: admin) if user_id else None
    return SimpleNamespace(user=user, authenticated_user=user)


class AccountAccessTest(unittest.TestCase):
    def setUp(self):
        self.repo = Mock()
        self.repo.list.return_value = ([], '')
        self.notifications = NotificationHandler(self.repo)
        self.subscriptions = SubscriptionHandler(self.repo)

    def test_private_lists_are_owner_scoped(self):
        for handler in [self.notifications, self.subscriptions]:
            with self.assertRaises(Unauthenticated):
                handler.list(ListOptions('users/7'), context())
            for parent in [None, 'users/8']:
                with self.assertRaises(PermissionDenied):
                    handler.list(ListOptions(parent), context(7))
            self.assertEqual(handler.list(ListOptions('users/7'), context(7)), ([], ''))
        self.notifications.list(ListOptions(None), context(1, admin=True))
        self.assertEqual(3, self.repo.list.call_count)

    def test_notification_updates_only_allow_own_read_status(self):
        dest = SimpleNamespace(name='users/7/notifications/1')
        for actor, mask in [(context(8), ['unread']), (context(7), ['content']), (context(7), [])]:
            with self.assertRaises(PermissionDenied):
                self.notifications.update(dest, FieldMask(mask), actor)
        self.repo.get.assert_not_called()

    def test_cannot_change_another_users_subscriptions(self):
        with self.assertRaises(PermissionDenied):
            self.subscriptions.delete('users/8/subscriptions/1', context(7))
        with self.assertRaises(PermissionDenied):
            self.subscriptions.create('users/8', Mock(), context(7))
        self.repo.get.assert_not_called()

    @patch('handlers.activity_handler.ResourceViewVisitor')
    @patch('handlers.activity_handler.find_resource')
    def test_public_timeline_excludes_downloads_and_unpublished_content(self, find, visitor):
        package = Mock(spec=ModelPackage, state=pb.NORMAL, author_id=7)
        hidden = Mock(spec=ModelPackage, state=pb.HIDDEN, author_id=7)
        find.side_effect = [package, package, hidden]
        visitor.return_value.visit.return_value = None
        self.repo.list.return_value = ([
            SimpleNamespace(name=f'users/7/activities/{i}', action=a, resource_name='test',
                            create_time=get_now())
            for i, a in enumerate([pb.CREATE, pb.DOWNLOAD, pb.UPDATE])
        ], '')
        results, _ = ActivityHandler(self.repo).list(ListOptions('users/7'), context())
        self.assertEqual([pb.CREATE], [a.action for a in results])
        visitor.return_value.visit.assert_called_once_with(package)


class PublicGatewayAccessTest(unittest.TestCase):
    def setUp(self):
        self.packages = Mock()
        self.binaries = Mock()
        self.package_handler = PackageHandler(self.packages, self.binaries, Mock())
        self.binary_handler = BinaryHandler(self.binaries, self.packages, Mock())
        self.public = SimpleNamespace(name='categories/1/packages/2', author_id=7, state=pb.NORMAL,
                                      download_count=0)
        self.binary = SimpleNamespace(name=self.public.name + '/binaries/3', file=None,
                                      download_count=0, cloud_disk_file='legacy-link')
        self.packages.get.return_value = self.public
        self.request = pb.ListBinariesRequest(parent=self.public.name)

    @patch('handlers.binary_handler.Statistic')
    def test_anonymous_list_packages_versions_and_legacy_download(self, stats):
        self.packages.list.return_value = ([self.public, SimpleNamespace(state=pb.HIDDEN)], 'next')
        self.binaries.list.return_value = ([self.binary], 'more')
        self.assertEqual(([self.public], 'next'), self.package_handler.list(ListOptions(None), context()))
        self.assertEqual(([self.binary], 'more'), self.binary_handler.list_binaries(self.request, context()))
        result = self.binary_handler.download_binary(self.binary, context())
        self.assertEqual('legacy-link', result.cloud_disk_file)
        self.assertEqual(1, result.download_count)
        stats.load_today.return_value.increment_download.assert_called_once()

    @patch('handlers.binary_handler.Statistic')
    def test_nonpublic_resources_require_author_or_admin_before_side_effects(self, stats):
        for state in (pb.HIDDEN, pb.UNDER_REVIEW):
            self.public.state = state
            for user in (context(), context(9)):
                with self.assertRaises(NotFound):
                    self.package_handler.get(self.public.name, user)
                with self.assertRaises(NotFound):
                    self.binary_handler.list_binaries(self.request, user)
                with self.assertRaises(NotFound):
                    self.binary_handler.download_binary(self.binary, user)
            for user in (context(7), context(1, admin=True)):
                self.assertIs(self.public, self.package_handler.get(self.public.name, user))
        stats.load_today.assert_not_called()
        self.binaries.update.assert_not_called()

    def test_unauthorized_thread_state_or_metadata_updates(self):
        repo = Mock()
        for field in ['state', 'author_id', 'view_count']:
            with self.assertRaises(PermissionDenied):
                ThreadHandler(repo).update(SimpleNamespace(state=pb.NORMAL),
                                           FieldMask([field]), context(7))
        repo.update.assert_not_called()
