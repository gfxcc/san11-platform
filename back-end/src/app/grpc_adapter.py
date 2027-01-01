from __future__ import annotations

import functools
import logging
import os
from typing import Callable, TypeVar

import grpc
from google.protobuf import message

from core.common.env import is_prod
from core.errors.exceptions import Excep
from app.request_limits import production_limits
from app.handler_context import HandlerContext

logger = logging.getLogger(os.path.basename(__file__))

_SELF_T = TypeVar('_SELF_T')
_REQUEST_T = TypeVar('_REQUEST_T', bound=message.Message)
_RESPONSE_T = TypeVar('_RESPONSE_T')

_STATUS_CODES = {
    3: grpc.StatusCode.INVALID_ARGUMENT,
    5: grpc.StatusCode.NOT_FOUND,
    6: grpc.StatusCode.ALREADY_EXISTS,
    7: grpc.StatusCode.PERMISSION_DENIED,
    8: grpc.StatusCode.RESOURCE_EXHAUSTED,
    9: grpc.StatusCode.FAILED_PRECONDITION,
    12: grpc.StatusCode.UNIMPLEMENTED,
    16: grpc.StatusCode.UNAUTHENTICATED,
}


def grpc_abort_on_exception(
        func: Callable[[_SELF_T, _REQUEST_T, HandlerContext], _RESPONSE_T],
) -> Callable[[_SELF_T, _REQUEST_T, grpc.ServicerContext], _RESPONSE_T]:
    @functools.wraps(func)
    def wrapper(
            this: _SELF_T,
            request: _REQUEST_T,
            context: grpc.ServicerContext) -> _RESPONSE_T:
        try:
            if is_prod():
                production_limits.check(func.__name__, request, dict(context.invocation_metadata()))
            handler_context = HandlerContext.from_service_context(context)
            return func(this, request, handler_context)
        except Excep as err:
            # Requests, metadata and exception messages may contain passwords,
            # session IDs, email addresses and verification codes.
            logger.info('RPC %s rejected code=%s', func.__name__, err.code)
            context.abort(
                code=_STATUS_CODES.get(err.code, grpc.StatusCode.UNKNOWN),
                details=err.message,
            )
        except Exception as err:
            logger.error('RPC %s failed type=%s', func.__name__, type(err).__name__)
            context.abort(code=grpc.StatusCode.INTERNAL, details='Internal error')
    return wrapper
