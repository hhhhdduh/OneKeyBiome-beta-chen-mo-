# -*- coding: utf-8 -*-
# V16 群系目录：原版表 / 模组扩展 / 世界采样 / 置顶 / 搜索
# Python 2 (ModSDK 3.x)
import mod.client.extraClientApi as clientApi

from v16Config import (BIOMES_PATH, EXTRA_BIOMES_PATH, EXTRA_PINNED_KEY,
                      DEFAULT_BIOME, DIM_OVERWORLD, DIM_SHORT)


def _readJson(path):
    try:
        d = clientApi.GetModConfigJson(path)
        if isinstance(d, dict):
            return d
    except Exception:
        pass
    return None


class BiomeCatalog(object):

    def __init__(self):
        self.vanilla = []
        self.extra = []
        self.sampled = {}       # id -> {'id','cn','source':'world'}
        self.pinned = []
        self._load()

    # ---------------- 三个来源 ----------------
    def _load(self):
        d = _readJson(BIOMES_PATH)
        self.vanilla = list((d or {}).get('biomes') or [])
        e = _readJson(EXTRA_BIOMES_PATH)
        self.extra = list((e or {}).get('biomes') or [])
        self.pinned = self._loadPinned()

    def _loadPinned(self):
        try:
            comp = clientApi.GetEngineCompFactory().CreateConfigClient(clientApi.GetLevelId())
            d = comp.GetConfigData(EXTRA_PINNED_KEY, False)
            if isinstance(d, dict) and isinstance(d.get('pinned'), list):
                return [str(x) for x in d['pinned']]
        except Exception:
            pass
        return []

    def _savePinned(self):
        try:
            comp = clientApi.GetEngineCompFactory().CreateConfigClient(clientApi.GetLevelId())
            comp.SetConfigData(EXTRA_PINNED_KEY, {'pinned': self.pinned}, False)
        except Exception:
            pass

    def AddSampled(self, names):
        """把世界里实际出现、但目录里没有的群系名补进来（兼容其他模组的关键路径）。"""
        known = set(self.AllIds())
        added = 0
        for n in (names or []):
            if not n:
                continue
            n = str(n)
            full = n if ':' in n else 'minecraft:' + n
            if full in known or full in self.sampled:
                continue
            short = full.split(':')[-1]
            self.sampled[full] = {
                'id': full, 'name': short,
                'cn': u'%s（世界里出现过）' % short,
                'source': 'world',
                'dimension': -1,       # 通用：三个维度都能看到
            }
            added += 1
        return added

    def AllIds(self):
        out = []
        for group in (self.vanilla, self.extra, self.sampled.values()):
            for b in group:
                out.append(b.get('id'))
        return [x for x in out if x]

    # ---------------- 列表输出 ----------------
    def Items(self, keyword=u'', priorityDim=DIM_OVERWORLD):
        """排序：置顶 > 当前维度(含通用) > 其它维度；keyword 按中文名或 ID 过滤。

        「在哪个维度就优先展示哪个维度的东西」= 该维度的群系排最前，
        其它维度不隐藏，排在后面并带 [下界]/[末地] 标签，方便随意切换查看。
        """
        merged = {}
        order = []
        for group in (self.vanilla, self.extra, self.sampled.values()):
            for b in group:
                bid = b.get('id')
                if not bid or bid in merged:
                    continue
                merged[bid] = b
                order.append(bid)

        kw = (keyword or u'').strip().lower()
        def match(b):
            if not kw:
                return True
            return (kw in str(b.get('id', '')).lower()
                    or kw in str(b.get('cn', '')).lower()
                    or kw in str(b.get('name', '')).lower())

        pinned, here = [], []
        for bid in order:
            b = merged[bid]
            if not match(b):
                continue
            item = dict(b)
            item['pinned'] = bid in self.pinned
            dim = int(item.get('dimension', DIM_OVERWORLD))
            item['dimension'] = dim
            # V16.5：按维度**严格筛选**。
            # 之前是「当前维度排前面、其它维度也留在列表里」，所以切到下界还能看到一堆主世界群系，
            # 列表长到划不到底。现在只留本维度（-1 = 世界采样到的通用群系，三边都留）。
            if dim not in (-1, priorityDim):
                continue
            if item['pinned']:
                pinned.append(item)
            else:
                here.append(item)
        pinned.sort(key=lambda x: self.pinned.index(x['id']) if x['id'] in self.pinned else 999)
        return pinned + here

    def Find(self, bid):
        for b in self.Items():
            if b['id'] == bid:
                return b
        return {'id': bid, 'name': bid.split(':')[-1], 'cn': bid, 'source': 'unknown'}

    def Label(self, bid):
        b = self.Find(bid)
        cn = b.get('cn') or b.get('name') or bid
        if b.get('pinned'):
            cn = u'★ ' + cn
        return cn

    # ---------------- 置顶 ----------------
    def IsPinned(self, bid):
        return bid in self.pinned

    def TogglePin(self, bid):
        """长按菜单里的「置顶」：已经在最前就取消置顶，否则移到最前面。"""
        if bid in self.pinned:
            self.pinned.remove(bid)
            act = u'取消置顶'
        else:
            self.pinned.insert(0, bid)
            self.pinned = self.pinned[:20]
            act = u'已置顶到最前'
        self._savePinned()
        return act

    def Suggested(self):
        return DEFAULT_BIOME
