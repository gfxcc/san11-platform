import hashlib
import logging
import os
import re
import secrets
import time
import uuid
from typing import List, Optional, Tuple

from app.handler_context import HandlerContext
from core.models.base import (FieldMask, HandlerBase, ListOptions, ModelBase,
                                merge_resource)
from core.models.base.common.list_options.parser import FilterItem, OrderByItem
from models.model_user import (DEFAULT_USER_AVATAR, ModelUser,
                                      default_user_settings, get_user_by_email,
                                      validate_email, validate_new_user,
                                      validate_username)
from models.plugins.tracklifecycle import Action, ModelActivity
from repositories.resource_repository import repository_for
from integrations.files.file_server import (BucketClass, FileServer, FileServerType,
                                      get_file_server)
from core.time_util import get_now
from core.auth.user_util import normalize_email, verify_password

from core.auth.session import Session
from core.errors.exceptions import InvalidArgument, NotFound, Unauthenticated
from integrations.db.db_util import run_sql_with_param, run_sql_with_param_and_fetch_one
from integrations.notifications.mail_config import Kind
from integrations.notifications.notifier import Notifier, create_message

CODE_TTL_SECONDS = 15 * 60
logger = logging.getLogger(os.path.basename(__file__))


class UserHandler(HandlerBase):
    def __init__(self, user_repository=None, activity_repository=None):
        self.user_repository = user_repository or repository_for(ModelUser)
        self.activity_repository = activity_repository or repository_for(ModelActivity)

    def create_user(self, parent: str, user: ModelUser,
                    handler_context: HandlerContext) -> Tuple[ModelUser, Session]:
        user = self.create(parent, user, handler_context)
        session = Session.create(user.user_id)
        return user, session

    def create(self, parent: str, user: ModelUser,
               handler_context: HandlerContext) -> ModelUser:
        user.image_url = DEFAULT_USER_AVATAR
        user.settings = default_user_settings()
        validate_new_user(user)

        self.user_repository.create(parent=parent, resource=user)

        # actor_info is not available since the user_id is not avaiable until the user is created.
        # Create the activity after the user is created.
        self.activity_repository.create(
            parent=user.name,
            resource=ModelActivity(name='',
                                   create_time=get_now(),
                                   action=Action.CREATE.value,
                                   resource_name=user.name))
        return user

    def get(self, name: str, handler_context) -> ModelUser:
        user = self.user_repository.get(name)
        return user

    def list(self, list_options: ListOptions, handler_context: HandlerContext) -> Tuple[List[ModelUser], str]:
        # A redacted result must not be usable to query private fields indirectly.
        # Mentions use exact and wildcard username matches.
        try:
            if list_options.filter and FilterItem.from_str(list_options.filter).field_name != 'username':
                raise InvalidArgument('仅支持按用户名搜索')
            if any(item.field_name not in {'username', 'create_time', 'update_time', 'subscriber_count'}
                   for item in OrderByItem.from_str(list_options.order_by)):
                raise InvalidArgument('不支持的用户排序字段')
        except (ValueError, IndexError):
            raise InvalidArgument('用户筛选或排序条件无效') from None
        if list_options.page_size < 1 or list_options.watermark < 0:
            raise InvalidArgument('用户分页参数无效')
        list_options.page_size = min(list_options.page_size, 100)
        return self.user_repository.list(list_options)

    def update(self, update_resource: ModelUser, update_mask: FieldMask, handler_context: HandlerContext) -> ModelUser:
        base_user = self.user_repository.get(update_resource.name)
        user: ModelUser = merge_resource(
            base_user, update_resource, update_mask)
        if user.image_url != base_user.image_url:
            if base_user.image_url and base_user.image_url != DEFAULT_USER_AVATAR:
                file_server = get_file_server(FileServerType.GCS)
                try:
                    file_server.delete_file(
                        BucketClass.REGULAR, base_user.image_url)
                except Exception as err:
                    logger.error('Failed to delete previous avatar: %s', type(err).__name__)
        if user.username != base_user.username:
            validate_username(user.username)
        if user.email != base_user.email:
            validate_email(user.email)
        # Write only the intended fields. Concurrent profile changes must not
        # overwrite a newer password hash, role or notification preference.
        return self.user_repository.update_fields(
            user, update_mask.paths, actor_info=user.user_id)

    def sign_in(self, user: ModelUser, password: str, handler_context: HandlerContext) -> Tuple[ModelUser, str]:
        if not verify_password(password, user.hashed_password):
            raise Unauthenticated(message='用户名,密码 不匹配')

        return user, Session.create(user.user_id).sid

    def send_verification_code(self, email: str, handler_context: HandlerContext) -> None:
        # Account verification must go to a single address, with no display name.
        if len(email) > 254 or not re.fullmatch(r'[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+', email):
            raise InvalidArgument('无效的邮箱地址')
        verification_code = generate_verification_code(email)
        Notifier().send_email(create_message(
            receiver=email,
            subject='账号验证码',
            receiver_avatar=None,
            content=verification_code,
            link=None,
            notification_type='账号验证',
            footer_reason='你收到这封邮件，是因为你正在验证 San11 分享平台账号。',
        ), kind=Kind.VERIFICATION)

    def verify_email(self, email: str, verification_code: str, context) -> Tuple[bool, Optional[ModelUser]]:
        if not verify_code(email, verification_code):
            raise Unauthenticated('验证码不正确')
        try:
            user = get_user_by_email(normalize_email(email))
        except NotFound:
            user = None
        return True, user


def _code_digest(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def generate_verification_code(email: str) -> str:
    # Keep the existing text column and UUID format for the email. Old
    # unbounded plaintext codes are not accepted, so users must request a new one.
    code = str(uuid.uuid4())
    expires = int(time.time()) + CODE_TTL_SECONDS
    run_sql_with_param(
        'INSERT INTO verification_codes (email, code) VALUES (%(email)s, %(code)s) '
        'ON CONFLICT (email) DO UPDATE SET code=EXCLUDED.code',
        {'email': normalize_email(email), 'code': f'{expires}:{_code_digest(code)}'})
    return code


def verify_code(email: str, code: str, *, consume: bool = False) -> bool:
    # VerifyEmail is a non-consuming step of the existing multi-page forms.
    # Final mutations must win an atomic compare-and-delete before proceeding.
    if not code or len(code) != 36:
        return False
    email = normalize_email(email)
    row = run_sql_with_param_and_fetch_one(
        'SELECT code FROM verification_codes WHERE email=%(email)s',
        {'email': email})
    if not row:
        return False
    expires, _, digest = row[0].partition(':')
    if not expires.isascii() or not expires.isdigit() or len(expires) > 12:
        return False
    if (int(expires) <= int(time.time()) or not digest.isascii()
            or not secrets.compare_digest(digest, _code_digest(code))):
        return False
    if not consume:
        return True
    return run_sql_with_param_and_fetch_one(
        'DELETE FROM verification_codes WHERE email=%(email)s AND code=%(code)s RETURNING 1',
        {'email': email, 'code': row[0]}) is not None
