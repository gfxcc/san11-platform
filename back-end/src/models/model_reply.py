import datetime

import attrs

from core.rich_text import editor_html

from core.models.base import (Attrib, DatetimeAttrib, InitModel, IntAttrib,
                                ModelBase, StrAttrib)
from models.plugins.tracklifecycle import TrackLifecycle
from models.plugins.likeable import Likeable

from app.protos import san11_platform_pb2 as pb


@InitModel(
    db_table='replies',
    proto_class=pb.Reply,
)
@attrs.define
class ModelReply(Likeable, TrackLifecycle, ModelBase[pb.Reply]):
    # Resource name. It is `{parent}/replies/{resource_id}/`
    # E.g. `categories/123/packages/456/comments/789/replies/234`
    name: str = StrAttrib()
    author_id: int = IntAttrib()
    # TODO: rename to content
    text: str = StrAttrib(proto_converter=editor_html)
    create_time: datetime.datetime = DatetimeAttrib()
    update_time: datetime.datetime = DatetimeAttrib()

    # Attributes for Likeable
    like_count: int = IntAttrib(
        # Migrated from `upvote_count`
        db_path='upvote_count')
    dislike_count: int = IntAttrib()

    @property
    def content(self) -> str:
        '''Alias for text. Prefer to use content instead of text.'''
        return self.text
