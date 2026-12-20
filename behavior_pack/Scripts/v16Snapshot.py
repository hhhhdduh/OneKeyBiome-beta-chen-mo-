# -*- coding: utf-8 -*-
# V16 撤回快照：记录生成前的方块、群系、氛围，撤回时逐项还原
# Python 2 (ModSDK 3.x)
import mod.server.extraServerApi as serverApi

from v16Config import EXTRA_STACK_KEY, MAX_UNDO_STACK, BATCH


class Snapshot(object):
    """所有数据用 list/int/str/bool 存，保证能塞进 SetExtraData 和事件。"""

    def __init__(self):
        self.stamp = None       # 本次生成的标识：群系+坐标+时间戳，UI 显示用
        self.blocks = []        # 生成「前」的方块 [x,y,z,name,aux]
        self.biomes = []        # 生成「前」的群系 [x,y,z,oldBiomeName]
        self.coreVolume = None  # [x0,y0,z0,x1,y1,z1,oldBiomeName]
        self.info = None        # 原氛围参数 dict
        self.infoFor = None     # 该氛围属于哪个群系
        # ---- 重做用：生成「后」的状态 ----
        self.afterBlocks = []   # [x,y,z,name,aux] 生成后该位置应是什么
        self.afterBiome = ''    # 目标群系全名
        self.afterInfo = None   # 目标氛围参数 dict
        self.areaKey = None
        self.areaBox = None     # [x0,y0,z0,x1,y1,z1] 常加载区范围，重做时重建
        self.dim = 0
        self.targetBiome = ''

    # ---------------- 记录 ----------------
    def RecordBlock(self, blockInfo, pos, dim):
        try:
            bd = blockInfo.GetBlockNew(tuple(pos), dim) or {}
            name = str(bd.get('name') or 'minecraft:air')
            aux = int(bd.get('aux', 0) or 0)
            self.blocks.append([int(pos[0]), int(pos[1]), int(pos[2]), name, aux])
        except Exception:
            pass

    def RecordBiome(self, biomeComp, pos, dim, fallback=None):
        """服务端 GetBiomeName(pos, dim) 优先；不可用则退回客户端采样值。"""
        name = None
        try:
            name = biomeComp.GetBiomeName(tuple(pos), dim)
        except Exception:
            name = None
        if not name:
            name = fallback
        if not name:
            return
        self.biomes.append([int(pos[0]), int(pos[1]), int(pos[2]), str(name)])

    def RecordInfo(self, biomeComp, biomeName):
        """SetBiomeInfo 改的是全局群系参数，撤回前先读回原值。"""
        try:
            info = biomeComp.GetBiomeInfo(biomeName)
            if isinstance(info, dict):
                self.info = dict(info)
                self.infoFor = str(biomeName)
        except Exception:
            self.info = None

    # ---------------- 记录「生成后」状态（重做用） ----------------
    def RecordAfterBlock(self, pos, name, aux=0):
        self.afterBlocks.append([int(pos[0]), int(pos[1]), int(pos[2]),
                                 str(name), int(aux or 0)])

    def SetAfter(self, fullBiome, infoDict):
        self.afterBiome = str(fullBiome)
        self.targetBiome = str(fullBiome)
        self.afterInfo = dict(infoDict or {})

    # ---------------- 多级撤销栈 ----------------
    def ToDict(self):
        return {
            'version': 1,
            'stamp': self.stamp,
            'blocks': self.blocks,
            'biomes': self.biomes,
            'coreVolume': self.coreVolume,
            'info': self.info,
            'infoFor': self.infoFor,
            'afterBlocks': self.afterBlocks,
            'afterBiome': self.afterBiome,
            'afterInfo': self.afterInfo,
            'areaKey': self.areaKey,
            'areaBox': self.areaBox,
            'dim': self.dim,
            'targetBiome': self.targetBiome,
        }

    @staticmethod
    def FromDict(data):
        s = Snapshot()
        if not isinstance(data, dict):
            return s
        s.stamp = data.get('stamp')
        s.blocks = data.get('blocks') or []
        s.biomes = data.get('biomes') or []
        s.coreVolume = data.get('coreVolume')
        s.info = data.get('info')
        s.infoFor = data.get('infoFor')
        s.afterBlocks = data.get('afterBlocks') or []
        s.afterBiome = str(data.get('afterBiome') or '')
        s.afterInfo = data.get('afterInfo')
        s.areaKey = data.get('areaKey')
        s.areaBox = data.get('areaBox')
        s.dim = int(data.get('dim', 0))
        s.targetBiome = str(data.get('targetBiome') or s.afterBiome)
        return s

    @staticmethod
    def _comp(levelId):
        return serverApi.GetEngineCompFactory().CreateExtraData(levelId)

    @staticmethod
    def _readStack(levelId):
        try:
            d = Snapshot._comp(levelId).GetExtraData(EXTRA_STACK_KEY)
            if isinstance(d, dict) and isinstance(d.get('stack'), list):
                return d['stack']
        except Exception:
            pass
        return []

    @staticmethod
    def _writeStack(levelId, stack):
        try:
            Snapshot._comp(levelId).SetExtraData(
                EXTRA_STACK_KEY, {'version': 2, 'stack': stack}, True)
        except Exception:
            pass

    @classmethod
    def Push(cls, levelId, snap):
        """生成完成后压栈；超过上限丢最老的一条。返回当前栈深。"""
        stack = cls._readStack(levelId)
        stack.append(snap.ToDict())
        if len(stack) > MAX_UNDO_STACK:
            stack = stack[-MAX_UNDO_STACK:]
        cls._writeStack(levelId, stack)
        return len(stack)

    @classmethod
    def Pop(cls, levelId):
        """弹出最近一次生成的快照；栈空返回 None。"""
        stack = cls._readStack(levelId)
        if not stack:
            return None
        item = stack.pop()
        cls._writeStack(levelId, stack)
        return cls.FromDict(item)

    @classmethod
    def Peek(cls, levelId):
        """看栈顶但不弹出，用于 UI 显示「下一次撤回会撤什么」。"""
        stack = cls._readStack(levelId)
        return cls.FromDict(stack[-1]) if stack else None

    @classmethod
    def Depth(cls, levelId):
        return len(cls._readStack(levelId))

    @classmethod
    def ClearAll(cls, levelId):
        cls._writeStack(levelId, [])

    # ---------------- 重做（分帧任务） ----------------
    def BuildRedoJobs(self):
        """把这条快照记录的「生成后状态」重新应用，得到和刚生成完一样的结果。"""
        jobs = []
        dim = self.dim
        full = self.afterBiome or self.targetBiome
        if not full:
            return jobs

        # 1) 群系：把所有被改过的点刷回目标群系（粒度和撤回一致）
        pts = [(p[0], p[1], p[2]) for p in self.biomes]
        for i in range(0, len(pts), BATCH):
            jobs.append(('biome_list', dim, pts[i:i + BATCH], full))

        # 2) 方块：按生成时写入的顺序放回
        for b in self.afterBlocks:
            jobs.append(('redo_block', dim, (b[0], b[1], b[2]),
                         {'name': str(b[3]), 'aux': int(b[4])}))

        # 3) 氛围
        if self.afterInfo:
            jobs.append(('biome_info', full, dict(self.afterInfo)))
        return jobs

    # ---------------- 还原（分帧任务） ----------------
    def BuildUndoJobs(self):
        """返回任务列表，交给主系统分帧消费，避免一帧塞几万次接口调用。"""
        jobs = []
        dim = self.dim

        # 1) 核心区整体还原一次（覆盖 SetBiomeByVolume 改过的整个长方体）
        if self.coreVolume:
            v = self.coreVolume
            if v[6]:
                jobs.append(('biome_volume', dim,
                             (v[0], v[1], v[2]), (v[3], v[4], v[5]), str(v[6])))

        # 2) 逐点还原（过渡环斑驳形状、边缘采样点），按原群系名分组批量
        groups = {}
        for p in self.biomes:
            name = str(p[3])
            groups.setdefault(name, []).append((p[0], p[1], p[2]))
        for name, pts in groups.items():
            for i in range(0, len(pts), BATCH):
                jobs.append(('biome_list', dim, pts[i:i + BATCH], name))

        # 3) 方块逆序还原（后写的先撤）
        for b in reversed(self.blocks):
            jobs.append(('undo_block', dim, (b[0], b[1], b[2]),
                         {'name': str(b[3]), 'aux': int(b[4])}))

        # 4) 氛围参数还原
        if self.info and self.infoFor:
            jobs.append(('biome_info', self.infoFor, dict(self.info)))

        return jobs

    @staticmethod
    def RestoreBiomeInfo(biomeComp, biomeName, info):
        """兼容 GetBiomeInfo 返回字段名不完全一致的情况。"""
        try:
            snow = info.get('snowAccumulation') or info.get('snow_accumulation') or (0.0, 0.0)
            if isinstance(snow, (list, tuple)) and len(snow) >= 2:
                snow = (float(snow[0]), float(snow[1]))
            else:
                snow = (0.0, 0.0)
            temp = float(info.get('temperature', 0.8))
            down = float(info.get('downfall', 0.4))
            rain = bool(info.get('isRain', info.get('is_rain', False)))
            biomeComp.SetBiomeInfo(biomeName, snow, temp, down, rain)
        except Exception:
            pass
