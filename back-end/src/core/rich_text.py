"""One HTML policy for editor inputs and previously saved rich text."""
import re

import nh3

from core.models.base import ProtoConverter

# Only simple CKEditor formatting. Do not allow arbitrary CSS functions or
# positioning. nh3 handles HTML parsing, URL validation and serialization.
_COLOR = r'(?:#[0-9a-fA-F]{3,8}|[a-zA-Z]{1,24}|(?:rgb|hsl)a?\([0-9.,% /+-]{3,72}\))'
_LENGTH = r'(?:[0-9]{1,4}(?:\.[0-9]{1,6})?(?:px|em|rem|%)?|auto)'
_STYLES = {
    'color': _COLOR, 'background-color': _COLOR, 'border-color': _COLOR,
    'text-align': 'left|center|right|justify', 'vertical-align': 'top|middle|bottom',
    'border-style': 'none|solid|dashed|dotted|double',
    **{key: _LENGTH for key in ('width', 'height', 'margin-left', 'border-width', 'padding')},
}


def _attribute(tag, name, value):
    if name == 'style':
        kept = []
        for pair in value.split(';'):
            key, _, val = pair.partition(':')
            key, val = key.strip().lower(), val.strip()
            if key in _STYLES and re.fullmatch(_STYLES[key], val):
                kept.append(f'{key}:{val}')
        return ';'.join(kept) or None
    if name == 'class':
        allowed = {'image', 'image-inline', 'image_resized', 'image-style-side',
                   'image-style-align-left', 'image-style-align-right', 'table',
                   'todo-list', 'todo-list__label', 'todo-list__label__description', 'mention'}
        return ' '.join(c for c in value.split()
                        if c in allowed or (tag == 'code' and re.fullmatch(r'language-[\w-]+', c))) or None
    if name == 'data-user-id' and not re.fullmatch('[0-9]{1,18}', value):
        return None
    if name == 'src' and (value.startswith('//') or not re.match(r'^(https?://|/|assets/|static/)', value, re.I)):
        return None
    return value


_CLEANER = nh3.Cleaner(
    tags=set('p br hr b strong i em s u sub sup mark h1 h2 h3 h4 h5 h6 a span div pre code '
             'blockquote ul ol li label input figure figcaption img table caption colgroup col '
             'thead tbody tfoot tr th td'.split()),
    clean_content_tags={'script', 'style', 'iframe', 'object', 'embed', 'svg', 'math', 'template'},
    attributes={'*': {'class', 'style', 'title'}, 'a': {'href', 'data-user-id', 'data-mention'},
                'img': {'src', 'alt', 'width', 'height'}, 'input': {'checked'},
                'td': {'rowspan', 'colspan'}, 'th': {'rowspan', 'colspan', 'scope'},
                'ol': {'start', 'reversed', 'type'}, 'li': {'value'}, 'col': {'span'}},
    set_tag_attribute_values={'input': {'type': 'checkbox', 'disabled': 'disabled'}},
    url_schemes={'https', 'http', 'mailto'}, attribute_filter=_attribute,
)


class EditorHTML(ProtoConverter):
    def to_model(self, value: str) -> str:
        return _CLEANER.clean(value)

    def from_model(self, value: str) -> str:
        # Protect legacy rows without mutating their original database values.
        return _CLEANER.clean(value)


editor_html = EditorHTML()
