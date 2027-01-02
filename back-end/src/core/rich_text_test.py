import unittest

from app.protos import san11_platform_pb2 as pb
from core.html_util import get_mentions
from core.rich_text import editor_html
from models.model_article import ModelArticle
from models.model_binary import ModelBinary
from models.model_comment import ModelComment
from models.model_package import ModelPackage
from models.model_reply import ModelReply
from models.model_thread import ModelThread


class EditorTest(unittest.TestCase):
    def test_editor_roundtrip(self):
        raw = ('<p style="color:hsl(12, 80%, 30%);text-align:center;position:fixed">'
               '<a class="mention" href="/users/31" data-user-id="31" data-mention="@作者">@作者</a>'
               '<a href="https://example.org/file">资源</a></p>'
               '<figure class="image"><img src="https://example.org/image.jpg" alt="示例"></figure>'
               '<table><tbody><tr><td colspan="2">版本</td></tr></tbody></table>'
               '<pre><code class="language-cpp">&lt;example&gt;</code></pre>'
               '<label><input type="checkbox" checked>完成</label>')
        clean = editor_html.to_model(raw)
        for kept in ('hsl(', 'text-align:center', 'data-mention', '/users/31',
                     'https://example.org/file', 'image.jpg', 'colspan', 'language-cpp',
                     '&lt;example&gt;', 'disabled', 'checked'):
            self.assertIn(kept, clean)
        self.assertNotIn('position', clean)
        self.assertEqual(next(iter(get_mentions(clean))).user_id, 31)
        self.assertEqual(clean, editor_html.from_model(clean))

    def test_policy_for_all_six_fields(self):
        raw = '<p onclick="removed">正文</p><iframe>removed</iframe><script>removed</script>'
        for model, message, field in [(ModelArticle, pb.Article, 'content'), (ModelThread, pb.Thread, 'content'),
                                      (ModelComment, pb.Comment, 'text'), (ModelReply, pb.Reply, 'text'),
                                      (ModelBinary, pb.Binary, 'description'), (ModelPackage, pb.Package, 'description')]:
            with self.subTest(model=model):
                obj = model.from_pb(message(**{field: raw}))
                self.assertEqual(getattr(obj, field), '<p>正文</p>')
                setattr(obj, field, raw)
                # Use the field converter via the base serializer, without fetching replies.
                from core.models.base.base_proto import ProtoSerializable
                self.assertEqual(getattr(ProtoSerializable.to_pb(obj), field), '<p>正文</p>')
                self.assertEqual(getattr(obj, field), raw)

    def test_restrict_embeds(self):
        clean = editor_html.to_model('<object>removed</object><a href="file:///test">文字</a>'
                                     '<img src="data:,removed"><span class="overlay">文本</span>')
        self.assertNotIn('removed', clean)
        self.assertNotIn('href=', clean)
        self.assertNotIn('overlay', clean)
