"""Report the first failed gate and verify the current route independently."""
import json
import os
import re
import sys

import check_live


def online_version():
    try:
        info = json.loads(check_live.fetch('/version.json'))
        if info.get('status') == 'verified' and re.fullmatch('[0-9a-f]{40}', info['sha']):
            check_live.check(info['sha'], True)
            return info['sha']
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        pass
    return ''


def report(previous, target, current, steps):
    gates = [('rollout', '虚拟机部署或本地健康检查'), ('homepage', '公网首页或版本核对'),
             ('health', 'API 健康检查'), ('catalog', '匿名 Gateway 目录或版本查询'),
             ('confirm', '完成切换或恢复路由'), ('confirmed', '最终版本核对')]
    failures = [label for key, label in gates if steps.get(key) == 'failure']
    result = ['### 生产部署失败', '失败环节为' + ('、'.join(failures) or '准备阶段，请查看失败步骤') + '。']
    if not current:
        result.append('暂时无法核实线上版本，请检查网站。')
    elif current == target:
        result.append(f'目标版本 `{current[:8]}` 仍在线，请核查失败步骤。')
    elif current == previous:
        restored = (steps.get('rollout') == 'success' and
                    steps.get('confirm') == 'success' and
                    any(steps.get(k) == 'failure'
                        for k in ('homepage', 'health', 'catalog')))
        result.append(('已回滚到' if restored else '当前仍为') + f'发布前版本 `{current[:8]}`。')
    else:
        result.append(f'当前线上版本 `{current[:8]}`，无法确认回滚状态。')
    return '\n\n'.join(result)


if __name__ == '__main__':
    if '--before' in sys.argv:
        with open(os.environ['GITHUB_OUTPUT'], 'a') as stream:
            print('sha=' + online_version(), file=stream)
    else:
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as stream:
            print(report(os.getenv('PREVIOUS_SHA'), os.environ['GITHUB_SHA'], online_version(),
                         {k[5:].lower(): v for k, v in os.environ.items() if k.startswith('GATE_')}), file=stream)
