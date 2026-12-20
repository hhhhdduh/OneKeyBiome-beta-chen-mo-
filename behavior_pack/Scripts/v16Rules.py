# -*- coding: utf-8 -*-
# V16 规则过滤：加载规则 JSON + 逐列按方块连续性探测垂直深度
# Python 2 (ModSDK 3.x)

AIR_NAMES = ('air', 'cave_air', 'void_air')


def _isAir(name):
    n = str(name or '').lower()
    if not n:
        return True
    return any(a in n for a in AIR_NAMES)


def _match(name, patterns):
    """包含匹配：'deepslate' 能命中 minecraft:deepslate_iron_ore 之类。"""
    n = str(name or '').lower()
    if not n:
        return False
    for p in (patterns or []):
        if str(p).lower() in n:
            return True
    return False


class RuleBook(object):
    def __init__(self, rulesDict):
        d = rulesDict or {}
        self.version = int(d.get('version', 1))
        self.default = dict(d.get('default') or {})
        self.profiles = dict(d.get('profiles') or {})

    def get(self, biome):
        p = dict(self.default)
        p.update(self.profiles.get(biome, {}))
        return p

    def summary(self, biome):
        p = self.get(biome)
        return u'%s：%s（深%s / 上限%s）' % (
            biome, p.get('note', p.get('mode', 'surface')),
            p.get('depth', 3), p.get('max_depth', 3))


def ResolveDepth(blockInfo, x, z, y, dim, rule, strategy, fixedH):
    """
    返回该 (x,z) 列实际应登记的层数 d（>=1）。
    auto     -> 从地表 y 向下逐格扫描，遇空气/停止方块/上限即停
    surface3 -> 强制 3
    fixed    -> 固定 fixedH（向下方向时）
    """
    if strategy == 'surface3':
        return 3
    if strategy == 'fixed':
        return max(1, int(fixedH))

    stratum = rule.get('stratum_blocks') or []
    stops = rule.get('stop_blocks') or []
    maxD = max(1, min(int(rule.get('max_depth', rule.get('depth', 3))), 64))
    stopOnAir = bool(rule.get('stop_on_air', True))

    d = 0
    for i in range(maxD):
        yy = y - i
        try:
            bd = blockInfo.GetBlockNew((x, yy, z), dim)
        except Exception:
            break
        name = (bd or {}).get('name') or ''
        if stopOnAir and _isAir(name):
            break                      # 矿洞 / 峡谷：不越过去
        if _match(name, stops):
            break                      # 石头 / 深板岩 / 基岩：地层结束
        if stratum and not _match(name, stratum):
            break                      # 不是该群系的地层方块：停
        d += 1
    return max(1, d)                   # 至少覆盖地表 1 层


def DepthRange(y, d, direction='down'):
    """自动/表层策略一律向下覆盖表层；fixed 策略由主流程另算。"""
    return int(y - d + 1), int(y)
