from __future__ import annotations

import logging
import os
from typing import Optional

import core.auth.iam_util as iam_util
from core.errors.exceptions import *
from core.errors.validation import require_permission
from app.grpc_adapter import grpc_abort_on_exception
from core.models.base import FieldMask, ListOptions
from models.model_article import ModelArticle
from models.model_binary import ModelBinary
from models.model_comment import ModelComment
from models.model_notification import ModelNotification
from models.model_package import ModelPackage
from models.model_reply import ModelReply
from models.model_tag import ModelTag
from models.model_thread import ModelThread
from models.model_user import (ModelUser, get_user_by_email,
                                      get_user_by_username, validate_email,
                                      validate_password, validate_username)
from models.plugins.subscribable import ModelSubscription
from models.plugins.tracklifecycle import Action
from repositories.package_review_repository import PackageReviewRepository
from repositories.resource_repository import repository_for
from app.grpc_service_registration import GeneratedSan11PlatformServicer
from app.protos import san11_platform_pb2 as pb
from app.service_dependencies import San11PlatformDependencies
from handlers.user_handler import verify_code
from core.resources.name_util import ResourceName
from core.resources.resource_parser import find_resource
from core.auth.session import Session
from core.auth.user_util import hash_password, is_email

logger = logging.getLogger(os.path.basename(__file__))


GrpcAbortOnExcep = grpc_abort_on_exception


class San11PlatformServicer(GeneratedSan11PlatformServicer):
    def __init__(
            self, dependencies: Optional[San11PlatformDependencies] = None):
        dependencies = dependencies or San11PlatformDependencies.create()
        self.package_handler = dependencies.package_handler
        self.binary_handler = dependencies.binary_handler
        self.image_handler = dependencies.image_handler
        self.comment_handler = dependencies.comment_handler
        self.reply_handler = dependencies.reply_handler
        self.user_handler = dependencies.user_handler
        self.activity_handler = dependencies.activity_handler
        self.general_handler = dependencies.general_handler
        self.tag_handler = dependencies.tag_handler
        self.admin_handler = dependencies.admin_handler
        self.article_handler = dependencies.article_handler
        self.thread_handler = dependencies.thread_handler
        self.notification_handler = dependencies.notification_handler
        self.subscription_handler = dependencies.subscription_handler
        self.thread_repository = repository_for(ModelThread)
        self.user_repository = repository_for(ModelUser)
        self.binary_repository = repository_for(ModelBinary)
    #############
    # New model #
    #############
    # Article

    @GrpcAbortOnExcep
    @iam_util.assert_login
    def CreateArticle(self, request, context):
        return self.article_handler.create(
            request.parent,
            ModelArticle.from_pb(request.article),
            context).to_pb()

    @GrpcAbortOnExcep
    def GetArticle(self, request, context):
        return self.article_handler.get(request.name, context).to_pb()

    @GrpcAbortOnExcep
    def ListArticles(self, request, context):
        articles, next_page_token = self.article_handler.list(
            ListOptions.from_request(request),
            context,
        )
        return pb.ListArticlesResponse(
            articles=[article.to_pb() for article in articles],
            next_page_token=next_page_token,
        )

    @GrpcAbortOnExcep
    @iam_util.assert_resource_owner('article.name')
    def UpdateArticle(self, request, context):
        return self.article_handler.update(
            ModelArticle.from_pb(request.article),
            FieldMask.from_pb(request.update_mask),
            context).to_pb()

    @GrpcAbortOnExcep
    @iam_util.assert_resource_owner('name')
    def DeleteArticle(self, request, context):
        return self.article_handler.delete_by_name(request.name, context).to_pb()

    # binaries
    @GrpcAbortOnExcep
    @iam_util.assert_resource_owner('parent', allow_admin=False)
    def CreateBinary(self, request, context):
        return self.binary_handler.create(
            request.parent,
            ModelBinary.from_pb(request.binary),
            context).to_pb()

    @GrpcAbortOnExcep
    def ListBinaries(self, request, context):
        binaries, next_page_token = self.binary_handler.list_binaries(
            request=request,
            handler_context=context,
        )
        return pb.ListBinariesResponse(
            binaries=[binary.to_pb() for binary in binaries],
            next_page_token=next_page_token,
        )

    @GrpcAbortOnExcep
    @iam_util.assert_resource_owner('binary.name', allow_admin=False)
    def UpdateBinary(self, request, context):
        return self.binary_handler.update(ModelBinary.from_pb(request.binary),
                                          FieldMask.from_pb(
                                              request.update_mask),
                                          context).to_pb()

    @GrpcAbortOnExcep
    @iam_util.assert_resource_owner('name', allow_admin=False)
    def DeleteBinary(self, request, context):
        return self.binary_handler.delete(request.name, context).to_pb()

    @GrpcAbortOnExcep
    def DownloadBinary(self, request, context):
        return self.binary_handler.download_binary(
            self.binary_repository.get(request.name), context).to_pb()

    # Comments
    @GrpcAbortOnExcep
    @iam_util.assert_login
    def CreateComment(self, request, context):
        return self.comment_handler.create(
            request.parent,
            ModelComment.from_pb(request.comment), context).to_pb()

    @GrpcAbortOnExcep
    def ListComments(self, request, context):
        comments, next_page_token = self.comment_handler.list(
            list_options=ListOptions.from_request(request),
            handler_context=context,
        )
        return pb.ListCommentsResponse(
            comments=[comment.to_pb() for comment in comments],
            next_page_token=next_page_token,
        )

    @GrpcAbortOnExcep
    @iam_util.assert_resource_owner('comment.name', allow_like=True)
    def UpdateComment(self, request, context):
        return self.comment_handler.update(
            ModelComment.from_pb(request.comment),
            FieldMask.from_pb(request.update_mask),
            context).to_pb()

    @GrpcAbortOnExcep
    @iam_util.assert_resource_owner('name')
    def DeleteComment(self, request, context):
        return self.comment_handler.delete(request.name, context).to_pb()

    # Reply
    @GrpcAbortOnExcep
    @iam_util.assert_login
    def CreateReply(self, request, context):
        return self.reply_handler.create(
            request.parent, ModelReply.from_pb(request.reply), context).to_pb()

    @GrpcAbortOnExcep
    @iam_util.assert_resource_owner('reply.name', allow_like=True)
    def UpdateReply(self, request, context):
        return self.reply_handler.update(
            ModelReply.from_pb(request.reply),
            FieldMask.from_pb(request.update_mask),
            context).to_pb()

    @GrpcAbortOnExcep
    @iam_util.assert_resource_owner('name')
    def DeleteReply(self, request, context):
        return self.reply_handler.delete(request.name, context).to_pb()

    # Thread
    @GrpcAbortOnExcep
    @iam_util.assert_login
    def CreateThread(self, request, context):
        created_thread = self.thread_handler.create(
            request.parent, ModelThread.from_pb(request.thread), context)
        return created_thread.to_pb()

    @GrpcAbortOnExcep
    def GetThread(self, request, context):
        return self.thread_handler.get(request.name, context).to_pb()

    @GrpcAbortOnExcep
    def ListThreads(self, request, context):
        threads, next_page_token = self.thread_handler.list_threads(
            list_options=ListOptions.from_request(request),
            handler_context=context,
        )
        return pb.ListThreadsResponse(
            threads=[thread.to_pb() for thread in threads],
            next_page_token=next_page_token,
        )

    @GrpcAbortOnExcep
    @iam_util.assert_resource_owner('thread.name')
    def UpdateThread(self, request, context):
        update_mask = FieldMask.from_pb(request.update_mask)
        thread = self.thread_repository.get(request.thread.name)
        if update_mask.paths != {'pinned'}:
            require_permission(context.user.is_admin() or thread.author_id == context.user.user_id)
        if 'pinned' in update_mask.paths:
            require_permission(
                bool(context.user) and (
                    context.user.is_admin() or
                    getattr(find_resource(
                        ResourceName.from_str(thread.name).parent),
                        'author_id', None) == context.user.user_id
                )
            )
        return self.thread_handler.update(ModelThread.from_pb(request.thread),
                                          update_mask,
                                          context).to_pb()

    @GrpcAbortOnExcep
    @iam_util.assert_resource_owner('name')
    def DeleteThread(self, request, context):
        return self.thread_handler.delete(request.name, context).to_pb()

    @GrpcAbortOnExcep
    @iam_util.assert_login
    def ListNotifications(self, request, context):
        notifications, next_page_token = self.notification_handler.list(
            list_options=ListOptions.from_request(request),
            handler_context=context,
        )
        return pb.ListNotificationsResponse(
            notifications=[notification.to_pb()
                           for notification in notifications],
            next_page_token=next_page_token,
        )

    @GrpcAbortOnExcep
    @iam_util.assert_login
    def UpdateNotification(self, request, context):
        return self.notification_handler.update(
            ModelNotification.from_pb(request.notification),
            FieldMask.from_pb(request.update_mask),
            context).to_pb()

    # Tags
    @GrpcAbortOnExcep
    @iam_util.assert_admin
    def CreateTag(self, request, context):
        return self.tag_handler.create(
            request.parent,
            ModelTag.from_pb(request.tag),
            context).to_pb()

    @GrpcAbortOnExcep
    @iam_util.assert_admin
    def DeleteTag(self, request, context):
        return self.tag_handler.delete(request.name, context).to_pb()

    @GrpcAbortOnExcep
    def ListTags(self, request, context):
        tags, next_page_token = self.tag_handler.list(
            list_options=ListOptions.from_request(request),
            handler_context=context,
        )
        return pb.ListTagsResponse(
            tags=[tag.to_pb() for tag in tags],
            next_page_token=next_page_token,
        )

    # package
    @GrpcAbortOnExcep
    @iam_util.assert_login
    def CreatePackage(self, request, context):
        return self.package_handler.create(
            request.parent, ModelPackage.from_pb(request.package), context).to_pb()

    @GrpcAbortOnExcep
    def GetPackage(self, request, context):
        package = self.package_handler.get(request.name, context).to_pb()
        self._attach_auto_review([package], context)
        return package

    def _attach_auto_review(self, packages, context):
        if not context.user or not context.user.is_admin():
            return
        pending = [package for package in packages if package.state == pb.UNDER_REVIEW]
        if pending:
            statuses = PackageReviewRepository().statuses([package.name for package in pending])
            for package in pending:
                package.auto_review.CopyFrom(statuses[package.name])

    @GrpcAbortOnExcep
    def ListPackages(self, request, context):
        packages, next_page_token = self.package_handler.list(
            list_options=ListOptions.from_request(request),
            handler_context=context,
        )
        messages = [package.to_pb() for package in packages]
        self._attach_auto_review(messages, context)
        return pb.ListPackagesResponse(
            packages=messages,
            next_page_token=next_page_token,
        )

    @GrpcAbortOnExcep
    def UpdatePackage(self, request, context):
        return self.package_handler.update(
            ModelPackage.from_pb(request.package),
            FieldMask.from_pb(
                request.update_mask),
            context).to_pb()

    @GrpcAbortOnExcep
    @iam_util.assert_admin
    def DeletePackage(self, request, context):
        return self.package_handler.delete(request.name, context).to_pb()

    @GrpcAbortOnExcep
    def SearchPackages(self, request, context):
        try:
            packages, next_page_token = self.package_handler.list(
                list_options=ListOptions(
                    None, 100, 0, '', f'package_name = "*{request.query}*"'),
                handler_context=context,
            )
        except Excep as e:
            logger.warning('SearchPackage rejected code=%s', e.code)
            return pb.SearchPackagesResponse()
        return pb.SearchPackagesResponse(packages=[package.to_pb() for package in packages])

    # activities

    @GrpcAbortOnExcep
    def ListActivities(self, request, context):
        activities, next_page_token = self.activity_handler.list(
            list_options=ListOptions.from_request(request),
            handler_context=context,
        )
        return pb.ListActivitiesResponse(
            activities=activities,
            next_page_token=next_page_token,
        )

    @GrpcAbortOnExcep
    @iam_util.assert_login
    def ToggleAction(self, request, context):
        return self.activity_handler.toggle(
            target=find_resource(request.target),
            action=Action.from_pb(request.action),
            handler_context=context,
        )

    # Subscription
    @GrpcAbortOnExcep
    @iam_util.assert_login
    def CreateSubscription(self, request, context):
        return self.subscription_handler.create(
            request.parent, ModelSubscription.from_pb(request.subscription), context).to_pb()

    @GrpcAbortOnExcep
    @iam_util.assert_login
    def ListSubscriptioins(self, request, context):
        subs, next_page_token = self.subscription_handler.list(
            list_options=ListOptions.from_request(request),
            handler_context=context,
        )
        return pb.ListSubscriptionsResponse(
            subscriptions=[subscription.to_pb() for subscription in subs],
            next_page_token=next_page_token,
        )

    @GrpcAbortOnExcep
    @iam_util.assert_login
    def UpdateSubscription(self, request, context):
        return self.subscription_handler.update(
            ModelSubscription.from_pb(request.subscription),
            FieldMask.from_pb(request.update_mask),
            context).to_pb()

    @GrpcAbortOnExcep
    @iam_util.assert_login
    def DeleteSubscription(self, request, context):
        return self.subscription_handler.delete(request.name,
                                                context).to_pb()

    # users
    @GrpcAbortOnExcep
    def CreateUser(self, request, context):
        # Registration cannot assign roles, IDs, counters, or other account fields.
        if request.parent:
            raise InvalidArgument('注册用户不能指定父资源')
        user = ModelUser.from_pb(pb.User(
            username=request.user.username, email=request.user.email, type=pb.User.REGULAR))
        validate_password(request.password)
        if not verify_code(user.email, request.verification_code, consume=True):
            raise Unauthenticated(message='邮箱未经验证')
        user.hashed_password = hash_password(request.password)
        created_user, session = self.user_handler.create_user(
            '', user, context)
        return pb.CreateUserResponse(
            user=created_user.to_pb(),
            sid=session.sid,
        )

    @GrpcAbortOnExcep
    def GetUser(self, request, context):
        user = self.user_handler.get(request.name, context)
        if context.user is not None and context.user.name == user.name:
            return user.to_pb()
        return user.to_public_pb()

    @GrpcAbortOnExcep
    def ListUsers(self, request, context):
        users, next_page_token = self.user_handler.list(
            list_options=ListOptions.from_request(request),
            handler_context=context,
        )
        return pb.ListUsersResponse(
            users=[user.to_public_pb() for user in users],
            next_page_token=next_page_token,
        )

    @GrpcAbortOnExcep
    @iam_util.assert_user('user.user_id')
    def UpdateUser(self, request, context):
        update_mask = FieldMask.from_pb(request.update_mask)
        # The repository selects by name, not the supplied numeric user_id.
        require_permission(request.user.name == context.user.name)
        require_permission(bool(update_mask.paths) and
                           update_mask.paths <= {'username', 'email', 'settings'})
        user = ModelUser.from_pb(request.user)
        if update_mask.has('email') and user.email != context.user.email:
            metadata = dict(context.service_context.invocation_metadata())
            code = metadata.get('x-san11-verification', '')
            if not code or not verify_code(user.email, code, consume=True):
                raise Unauthenticated('请验证新邮箱后重试')
        return self.user_handler.update(user, update_mask, context).to_pb()

    @GrpcAbortOnExcep
    def SignIn(self, request, context):
        if is_email(request.identity):
            user = get_user_by_email(request.identity)
        else:
            user = get_user_by_username(request.identity)
        password = request.password
        user, sid = self.user_handler.sign_in(
            user, password, context)
        return pb.SignInResponse(
            user=user.to_pb(),
            sid=sid,
        )

    @GrpcAbortOnExcep
    def SignOut(self, request, context):
        if context.session is not None:
            context.session.revoke()
        return pb.Status(code=0, message='登出成功')

    @GrpcAbortOnExcep
    def UpdatePassword(self, request, context):
        validate_password(request.password)
        update_user = self.user_repository.get(request.name)
        # Both recovery and changing a password in settings use the email step.
        if not verify_code(update_user.email, request.verification_code, consume=True):
            raise Unauthenticated(message='验证码不正确或已过期')
        update_user.hashed_password = hash_password(request.password)
        updated = self.user_handler.update(
            update_user, FieldMask({'hashed_password'}), context)
        Session.revoke_other_sessions(update_user.user_id, context.session)
        return updated.to_pb()

    @GrpcAbortOnExcep
    def SendVerificationCode(self, request, context):
        self.user_handler.send_verification_code(request.email, context)
        return pb.Empty()

    @GrpcAbortOnExcep
    def VerifyEmail(self, request, context):
        ret = pb.VerifyEmailResponse()
        try:
            ok, user = self.user_handler.verify_email(
                request.email, request.verification_code, context)
            ret = pb.VerifyEmailResponse(
                ok=ok,
            )
            setattr(ret, 'ok', ok)
            if user:
                getattr(ret, 'user').CopyFrom(user.to_public_pb())
        except Unauthenticated as err:
            setattr(ret, 'ok', False)
        return ret

    @GrpcAbortOnExcep
    def ValidateNewUser(self, request, context):
        try:
            user = ModelUser.from_pb(request.user)
            if user.email:
                validate_email(user.email)
            if user.username:
                validate_username(user.username)
            return pb.Status(code=0, message='')
        except (AlreadyExists, InvalidArgument) as err:
            return pb.Status(code=err.code, message=err.message)

    #############
    # Old model #
    #############

    # image

    @GrpcAbortOnExcep
    @iam_util.assert_resource_owner('parent', allow_admin=False)
    def CreateImage(self, request, context):
        return self.image_handler.create_image(request, context)

    # general
    @GrpcAbortOnExcep
    def GetStatistic(self, request, context):
        return self.general_handler.get_statistic(request, context)

    @GrpcAbortOnExcep
    @iam_util.assert_login
    @iam_util.assert_admin
    def GetAdminMessage(self, request, context):
        return self.admin_handler.get_admin_message(request, context)


    @GrpcAbortOnExcep
    @iam_util.assert_login
    @iam_util.assert_admin
    def GetSiteSettings(self, request, context):
        return self.admin_handler.get_site_settings(request, context)

    @GrpcAbortOnExcep
    @iam_util.assert_login
    @iam_util.assert_admin
    def UpdateSiteSettings(self, request, context):
        return self.admin_handler.update_site_settings(request, context)
