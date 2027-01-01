"""Shared authorization for public content and its child resources."""
from typing import Optional

from app.protos import san11_platform_pb2 as pb
from core.errors.exceptions import NotFound
from core.errors.validation import require_authenticated, require_permission
from core.resources.name_util import get_parent
from core.resources.resource_parser import find_resource
from models.model_article import ModelArticle
from models.model_package import ModelPackage
from models.model_thread import ModelThread
from models.model_user import ModelUser


def require_account(parent: Optional[str], user: Optional[ModelUser], *, admin_read=False):
    actor = require_authenticated(user)
    require_permission(parent == actor.name or (admin_read and actor.is_admin()))


def visible(resource, user: Optional[ModelUser]) -> bool:
    if resource.state == pb.NORMAL:
        return True
    if not user:
        return False
    return user.is_admin() or (
        resource.author_id == user.user_id and
        resource.state in (pb.UNDER_REVIEW, pb.HIDDEN)
    )


def require_visible(resource, user: Optional[ModelUser]):
    if not visible(resource, user):
        raise NotFound()


def require_thread_parent(parent: Optional[str], user: Optional[ModelUser]):
    if parent == 'discussion':
        return
    if not parent or '/packages/' not in parent:
        raise NotFound()
    package = find_resource(parent)
    if not isinstance(package, ModelPackage):
        raise NotFound()
    require_visible(package, user)


def require_comment_parent(parent: Optional[str], user: Optional[ModelUser]):
    if parent == 'website':  # legacy public message board
        return
    if not parent:
        raise NotFound()
    resource = find_resource(parent)
    if not isinstance(resource, (ModelThread, ModelArticle, ModelPackage)):
        raise NotFound()
    require_visible(resource, user)
    if isinstance(resource, ModelThread):
        require_thread_parent(get_parent(resource.name), user)
