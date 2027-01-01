import unittest
from check_gateway import check
from release_summary import report


class GatewayTest(unittest.TestCase):
    def test_rollback_requires_matching_live_revision(self):
        steps = {key: 'success' for key in ('rollout', 'confirm')}
        steps['catalog'] = 'failure'
        self.assertIn('已回滚', report('old', 'new', 'old', steps))
        for live in ('', 'new', 'other'):
            self.assertNotIn('已回滚', report('old', 'new', live, steps))
        steps['confirm'] = 'failure'
        self.assertNotIn('已回滚', report('old', 'new', 'old', steps))

    def test_public_reads(self):
        calls = []
        def get(path):
            calls.append(path)
            if path.startswith('categories/1/'):
                return {'packages': []}
            if '/binaries?' in path:
                return {'binaries': [{'name': 'categories/2/packages/7/binaries/5'}]}
            return {'packages': [{'state': 'NORMAL', 'name': 'categories/2/packages/7'}]}
        check(get)
        self.assertEqual(calls, ['categories/1/packages?pageSize=10',
                                 'categories/2/packages?pageSize=10',
                                 'categories/2/packages/7/binaries?pageSize=1'])

    def test_incompatible_response_fails_gate(self):
        for value in ([], None, [{'name': 'other'}]):
            with self.subTest(value=value):
                def get(path):
                    if 'binaries?' in path:
                        return {'binaries': value}
                    return {'packages': [{'state': 'NORMAL', 'name': 'categories/1/packages/3'}]}
                if value == []:
                    check(get)
                else:
                    with self.assertRaises(ValueError):
                        check(get)


if __name__ == '__main__':
    unittest.main()
