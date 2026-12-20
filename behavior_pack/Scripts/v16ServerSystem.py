# -*- coding: utf-8 -*-
# V16 服务端：矩形范围 / 规则自动深度 / 多级撤销栈 / 分帧
# Python 2 (ModSDK 3.x)
import math
import time
import mod.server.extraServerApi as serverApi

from v16Config import *
from v16Rules import RuleBook, ResolveDepth, DepthRange, _isAir
from v16Snapshot import Snapshot

ServerSystem = serverApi.GetServerSystemCls()


def _mix(seed, cx, cz):
    h = (int(seed) & 0xFFFFFFFF) ^ 0x9E3779B9
    h = (h ^ ((int(cx) * 0x85EBCA6B) & 0xFFFFFFFF)) & 0xFFFFFFFF
    h = (h ^ ((int(cz) * 0xC2B2AE35) & 0xFFFFFFFF)) & 0xFFFFFFFF
    h = ((h << 13) | (h >> 19)) & 0xFFFFFFFF
    h = (h * 0x27D4EB2F) & 0xFFFFFFFF
    return (h ^ (h >> 15)) & 0xFFFFFFFF


class _LCG(object):
    def __init__(self, seed):
        self.s = seed & 0xFFFFFFFF

    def next(self):
        self.s = (self.s * 1664525 + 1013904223) & 0xFFFFFFFF
        return self.s

    def randint(self, a, b):
        return a + (self.next() % (b - a + 1))

    def chance(self, p):
        if p <= 0:
            return False
        if p >= 1:
            return True
        return (self.next() % 10000) < int(p * 10000)


def _lowfreq(seed, cx, cz):
    return (_mix(seed, cx >> 3, cz >> 3) % 10000) / 10000.0


# V16.7：群系定位改成自己扫描（/locate biome 这条链实机不可靠）
LOCATE_STEP = 16
LOCATE_MAX_R = 512
LOCATE_BUDGET = 6000

# V16.5：这些群系地表就是水，召唤后不围会往四周灌
WATER_BIOMES = set([
    'ocean', 'deep_ocean', 'warm_ocean', 'lukewarm_ocean', 'cold_ocean',
    'deep_warm_ocean', 'deep_lukewarm_ocean', 'deep_cold_ocean',
    'frozen_ocean', 'deep_frozen_ocean', 'river', 'frozen_river',
])


def _falloff(d, rCore, band):
    if band <= 0:
        return 1.0 if d <= rCore else 0.0
    if d <= rCore:
        return 1.0
    return max(0.0, min(1.0, 1.0 - (d - rCore) / float(band)))


class SeedReplayServerSystem(ServerSystem):

    def __init__(self, namespace, systemName):
        ServerSystem.__init__(self, namespace, systemName)
        self.queue = []
        self.snapshot = None       # 仅生成过程中暂存，完成后压栈并置 None
        # 内存栈为主（保证本次会话一定可多级撤回）；
        # ExtraData 只负责跨会话持久化，读不回来也不影响本次会话。
        self.memStack = []
        try:
            self.memStack = list(Snapshot._readStack(serverApi.GetLevelId()) or [])
        except Exception:
            self.memStack = []
        # 恢复栈：撤回去的快照进这里，点「恢复」重新应用
        self.memRedo = []
        try:
            d = serverApi.GetEngineCompFactory().CreateExtraData(
                serverApi.GetLevelId()).GetExtraData(EXTRA_REDO_KEY)
            if isinstance(d, dict) and isinstance(d.get('stack'), list):
                self.memRedo = list(d['stack'])
        except Exception:
            self.memRedo = []
        self.ListenForEvent(MOD_NAMESPACE, CLIENT_SYSTEM,
                            EVT_SUMMON, self, self.OnSummonRequest)
        self.ListenForEvent(MOD_NAMESPACE, CLIENT_SYSTEM,
                            EVT_UNDO, self, self.OnUndoRequest)
        self.ListenForEvent(MOD_NAMESPACE, CLIENT_SYSTEM,
                            EVT_REDO, self, self.OnRedoRequest)
        self.ListenForEvent(MOD_NAMESPACE, CLIENT_SYSTEM,
                            EVT_QUERY_STACK, self, self.OnQueryStack)
        # ---- V16 新增：定位 / 跳转 / 当前位置 / 超平坦 / 群系采样 ----
        self.locateWait = {}       # command -> (playerId, biome)
        self.ListenForEvent(MOD_NAMESPACE, CLIENT_SYSTEM,
                            EVT_LOCATE, self, self.OnLocateRequest)
        self.ListenForEvent(MOD_NAMESPACE, CLIENT_SYSTEM,
                            EVT_TP, self, self.OnTpRequest)
        self.ListenForEvent(MOD_NAMESPACE, CLIENT_SYSTEM,
                            EVT_CURRENT_POS, self, self.OnCurrentPosRequest)
        self.ListenForEvent(MOD_NAMESPACE, CLIENT_SYSTEM,
                            EVT_DETECT_FLAT, self, self.OnDetectFlatRequest)
        self.ListenForEvent(MOD_NAMESPACE, CLIENT_SYSTEM,
                            EVT_SAMPLE_BIOMES, self, self.OnSampleBiomesRequest)
        self.ListenForEvent(MOD_NAMESPACE, CLIENT_SYSTEM,
                            EVT_SWITCH_DIM, self, self.OnSwitchDimRequest)
        # V16.11：/cxy 走官方自定义指令（behavior_pack/netease_commands/onekeybiome_cxy.json），
        # 这样才能有 Tab 补全和参数提示；不再用 CommandEvent 自己拦字符串。
        self.ListenForEvent(serverApi.GetEngineNamespace(),
                            serverApi.GetEngineSystemName(),
                            'CustomCommandTriggerServerEvent', self, self.OnCxyTrigger)
        self.ListenForEvent(serverApi.GetEngineNamespace(),
                            serverApi.GetEngineSystemName(),
                            'OnCommandOutputServerEvent', self, self.OnCommandOutput)
        self.ListenForEvent(MOD_NAMESPACE, CLIENT_SYSTEM,
                            EVT_CLEAR_STACK, self, self.OnClearStack)
        self.ListenForEvent(serverApi.GetEngineNamespace(),
                            serverApi.GetEngineSystemName(),
                            'OnScriptTickServer', self, self.OnTick)

    # ---------------- 多级撤销栈（内存 + 持久化双写） ----------------
    def _pushSnap(self, snap):
        levelId = serverApi.GetLevelId()
        self.memStack.append(snap.ToDict())
        if len(self.memStack) > MAX_UNDO_STACK:
            self.memStack = self.memStack[-MAX_UNDO_STACK:]
        try:
            Snapshot._writeStack(levelId, self.memStack)
        except Exception:
            pass
        return len(self.memStack)

    def _popSnap(self):
        levelId = serverApi.GetLevelId()
        item = None
        if self.memStack:
            item = self.memStack.pop()
        else:
            # 内存栈空（例如换了服务端实例）时再试持久化栈
            s = Snapshot.Pop(levelId)
            return s
        try:
            Snapshot._writeStack(levelId, self.memStack)
        except Exception:
            pass
        return Snapshot.FromDict(item)

    def _depth(self):
        return len(self.memStack)

    def _topLabel(self):
        if not self.memStack:
            return u'无'
        top = self.memStack[-1]
        return top.get('stamp') or top.get('targetBiome') or u'无'

    def _clearSnaps(self):
        self.memStack = []
        self.memRedo = []
        try:
            Snapshot.ClearAll(serverApi.GetLevelId())
            serverApi.GetEngineCompFactory().CreateExtraData(
                serverApi.GetLevelId()).SetExtraData(
                    EXTRA_REDO_KEY, {'version': 2, 'stack': []}, True)
        except Exception:
            pass

    # ---- 恢复栈 ----
    def _persistRedo(self):
        try:
            serverApi.GetEngineCompFactory().CreateExtraData(
                serverApi.GetLevelId()).SetExtraData(
                    EXTRA_REDO_KEY, {'version': 2, 'stack': self.memRedo}, True)
        except Exception:
            pass

    def _pushRedo(self, snap):
        self.memRedo.append(snap.ToDict())
        if len(self.memRedo) > MAX_REDO_STACK:
            self.memRedo = self.memRedo[-MAX_REDO_STACK:]
        self._persistRedo()
        return len(self.memRedo)

    def _popRedo(self):
        if not self.memRedo:
            return None
        item = self.memRedo.pop()
        self._persistRedo()
        return Snapshot.FromDict(item)

    def _redoDepth(self):
        return len(self.memRedo)

    def _redoTopLabel(self):
        if not self.memRedo:
            return u'无'
        top = self.memRedo[-1]
        return top.get('stamp') or top.get('afterBiome') or u'无'

    def _clearRedos(self):
        """一旦有新生成，恢复历史作废（标准 redo 语义）。"""
        self.memRedo = []
        self._persistRedo()

    # 撤回 / 恢复时只丢弃「生成类」任务，保留已弹出快照的还原/恢复任务
    GENERATE_KINDS = ('biome_batch', 'feature', 'tree', 'block')

    def _dropPendingGenerate(self):
        dropped = 0
        kept = []
        for job in self.queue:
            if job[0] in self.GENERATE_KINDS:
                dropped += 1
            else:
                kept.append(job)
        self.queue = kept
        return dropped

    # ---------------- 回执 ----------------
    def _stackInfo(self):
        """返回 (栈深, 栈顶标识)，供 UI 显示「可撤回 N 次 / 下一次撤什么」。"""
        return self._depth(), self._topLabel()

    def _reply(self, playerId, text, stack=None):
        data = self.CreateEventData()
        data['text'] = text
        depth, label = stack if stack else self._stackInfo()
        data['stack'] = int(depth)
        data['top'] = label
        data['redo'] = int(self._redoDepth())
        data['redoTop'] = self._redoTopLabel()
        try:
            self.NotifyToClient(playerId, EVT_RESULT, data)
        except Exception as e:
            print('[OneKeyV16.12] REPLY SEND FAILED player=%s err=%s' % (playerId, e))
        try:
            serverApi.GetEngineCompFactory().CreateCommand(
                serverApi.GetLevelId()).SetCommand('/say [OneKeyBiome] %s' % text)
        except Exception:
            pass

    def OnQueryStack(self, data):
        depth, label = self._stackInfo()
        self._reply((data or {}).get('playerId'),
                    u'可撤回 %d 次 ｜ 下一次：%s ｜ 可恢复 %d 次'
                    % (depth, label, self._redoDepth()),
                    stack=(depth, label))

    # ================= V16 新增：选择器背后的查询 =================
    def _sendToClient(self, playerId, evt, payload):
        d = self.CreateEventData()
        for k, v in payload.items():
            d[k] = v
        try:
            self.NotifyToClient(playerId, evt, d)
        except Exception:
            pass

    def _playerFoot(self, playerId):
        try:
            comp = serverApi.GetEngineCompFactory().CreatePos(playerId)
            p = comp.GetFootPos() or comp.GetPos()
            if p:
                return (int(p[0]), int(p[1]), int(p[2]))
        except Exception:
            pass
        return (0, 64, 0)

    # ---- 玩家所在维度（仓库：GetEntityDimensionId，0/1/2） ----
    def _playerDim(self, playerId):
        try:
            comp = serverApi.GetEngineCompFactory().CreateDimension(playerId)
            d = comp.GetEntityDimensionId()
            if isinstance(d, int) and d >= 0:
                return d
        except Exception:
            pass
        return DIM_OVERWORLD

    # ---- 下拉里的「前往该维度」：真的传送 ----
    def OnSwitchDimRequest(self, data):
        d = data or {}
        playerId = d.get('playerId')
        dim = int(d.get('dim', DIM_OVERWORLD))
        if dim not in DIM_ORDER:
            return
        pos = DIM_SAFE_POS.get(dim, DIM_SAFE_POS[DIM_OVERWORLD])
        ok = False
        try:
            # 仓库备注：pos 是玩家「头」的位置，比脚底低 1.62，给略高的安全落点
            ok = serverApi.GetEngineCompFactory().CreateDimension(
                playerId).ChangePlayerDimension(dim, tuple(pos))
        except Exception:
            ok = False
        self._sendToClient(playerId, EVT_DIM_RESULT, {
            'dim': dim,
            'ok': bool(ok),
            'msg': (u'已前往 %s' % DIM_NAMES.get(dim, u'?')) if ok
                   else u'切换维度失败（可能已在目标维度，或落点不可用）',
        })
        # 回执也进公共状态栏
        self._reply(playerId, u'维度切换：%s' % DIM_NAMES.get(dim, u'?'))

    # ---- 点击群系行：查命名空间 + 最近坐标 ----
    # ---------------- V16.11：/cxy 指令 ----------------
    # /cxy <群系> <起点x y z> <终点x y z> [改群系类型 true/false]
    # 群系支持 minecraft:xxx 或中文名；最后一位不填默认 false（只铺方块，不改群系类型）。
    def _biomeNameMap(self):
        """中文名 -> minecraft:id。配置在行为包 modconfigs 下，服务端直接读。"""
        m = getattr(self, '_nameMap', None)
        if m:
            return m
        m = {}
        for path in (BIOMES_PATH, EXTRA_BIOMES_PATH):
            try:
                d = serverApi.GetModConfigJson(path)
            except Exception as e:
                print('[OneKeyV16.12] CXY config failed %s: %s' % (path, e))
                continue
            for b in ((d or {}).get('biomes') or []):
                bid = str(b.get('id') or '')
                if not bid:
                    continue
                m[bid.lower()] = bid
                m.setdefault(bid.split(':')[-1].lower(), bid)
                cn = str(b.get('cn') or '').strip()
                if cn:
                    m[cn] = bid
                    m[cn.lower()] = bid
        self._nameMap = m
        print('[OneKeyV16.12] CXY name map %d entries' % len(m))
        return m

    def _resolveBiome(self, raw):
        """把玩家输入解析成 minecraft:id。认不出来返回 None。"""
        s2 = str(raw or '').strip()
        if not s2:
            return None
        m = self._biomeNameMap()
        if s2 in m:
            return m[s2]
        low = s2.lower()
        if low in m:
            return m[low]
        if ':' not in low and ('minecraft:' + low) in m:
            return m['minecraft:' + low]
        return None

    def OnCxyTrigger(self, data):
        d = data or {}
        args = d.get('args') or []
        origin = d.get('origin') or {}
        playerId = origin.get('entityId')
        vals = [a.get('value') for a in args]
        while len(vals) < 4:
            vals.append(None)
        raw_biome, p1, p2, doBiome = vals[0], vals[1], vals[2], vals[3]
        print('[OneKeyV16.12] CXY args biome=%r p1=%r p2=%r changeBiome=%r'
              % (raw_biome, p1, p2, doBiome))

        full = self._resolveBiome(raw_biome)
        if not full:
            print('[OneKeyV16.12] CXY unknown biome %r' % (raw_biome,))
            try:
                d['return_failed'] = True
                d['return_msg_key'] = u'认不出群系「%s」：请用 minecraft:xxx 或目录里的中文名' % raw_biome
            except Exception:
                pass
            return

        try:
            x1, y1, z1 = int(p1[0]), int(p1[1]), int(p1[2])
            x2, y2, z2 = int(p2[0]), int(p2[1]), int(p2[2])
        except Exception:
            try:
                d['return_failed'] = True
                d['return_msg_key'] = u'坐标不对：/cxy <群系> <x y z> <x y z> [true/false]'
            except Exception:
                pass
            return

        x0, x1 = min(x1, x2), max(x1, x2)
        y0, y1 = min(y1, y2), max(y1, y2)
        z0, z1 = min(z1, z2), max(z1, z2)
        dim = int(origin.get('dimension', 0) or 0)
        change = bool(doBiome) if doBiome is not None else False

        print('[OneKeyV16.12] CXY %s dim=%d rect [%d..%d]x[%d..%d]x[%d..%d] changeBiome=%s'
              % (full, dim, x0, x1, y0, y1, z0, z1, change))
        self.OnSummonRequest({
            'playerId': playerId,
            'biome': full.replace('minecraft:', ''),
            'scope': 'rect',
            'x0': x0, 'x1': x1, 'y0': y0, 'y1': y1, 'z0': z0, 'z1': z1,
            'changeBiome': change,
            'strategy': 'auto',
            'origin': 'manual', 'manualY': y1,
            'direction': 'down', 'band': 0,
            'onlyMatching': False, 'layerDecor': False,
            'dim': dim,
            'rules': BUILTIN_RULES,
            'noBlocks': False,
        })
        try:
            d['return_msg_key'] = u'已提交：%s ｜ %d,%d,%d → %d,%d,%d ｜ %s' % (
                full, x0, y0, z0, x1, y1, z1,
                u'改群系类型' if change else u'只铺方块')
        except Exception:
            pass

    def OnLocateRequest(self, data):
        """V16.7：不再依赖 /locate biome 命令，改成自己扫描。
        实机 session-87fc53e6：点群系名 → 右栏只出「（不可跳转）」，
        服务端日志里连一条 locate 命令回显都没有 —— SetCommand 那条链在当前引擎上不可靠。
        GetBiomeName 对未加载区块会用生成器算，正好适合拿来扫。"""
        d = data or {}
        playerId = d.get('playerId')
        bid = str(d.get('biome') or DEFAULT_BIOME)
        full = bid if ':' in bid else 'minecraft:' + bid
        target = full.split(':')[-1].lower()
        try:
            dim = int(d.get('dim', 0))
        except Exception:
            dim = 0
        try:
            pos = serverApi.GetEngineCompFactory().CreatePos(playerId).GetFootPos()
            px, py, pz = int(pos[0]), int(pos[1]), int(pos[2])
        except Exception:
            px, py, pz = 0, 64, 0
        print('[OneKeyV16.12] LOCATE REQ %s dim=%d from=(%d,%d,%d)'
              % (target, dim, px, py, pz))
        hit = self._findBiomeNear(target, dim, px, py, pz)
        if hit:
            print('[OneKeyV16.12] LOCATE HIT %s at %s' % (target, hit))
            self._sendToClient(playerId, EVT_LOCATE_RESULT,
                               {'biome': full, 'ok': True,
                                'x': hit[0], 'y': hit[1], 'z': hit[2],
                                'msg': u'扫描找到'})
        else:
            print('[OneKeyV16.12] LOCATE MISS %s' % target)
            self._sendToClient(playerId, EVT_LOCATE_RESULT,
                               {'biome': full, 'ok': False,
                                'msg': u'附近 %d 格内没扫到 %s'
                                       % (LOCATE_MAX_R, full)})

    def _findBiomeNear(self, target, dim, px, py, pz):
        """以玩家为心向外一圈圈扫群系，16 格一步，最多 LOCATE_MAX_R 格 / LOCATE_BUDGET 个采样点。"""
        try:
            comp = serverApi.GetEngineCompFactory().CreateBiome(serverApi.GetLevelId())
        except Exception as e:
            print('[OneKeyV16.12] LOCATE COMP FAILED %s' % e)
            return None
        y = py if py > 0 else 64
        step = LOCATE_STEP
        checked = 0
        r = 0
        while r <= LOCATE_MAX_R:
            if r == 0:
                pts = [(px, pz)]
            else:
                pts = []
                for t in range(-r, r + 1, step):
                    pts.append((px + t, pz - r))
                    pts.append((px + t, pz + r))
                for t in range(-r + step, r, step):
                    pts.append((px - r, pz + t))
                    pts.append((px + r, pz + t))
            for (x, z) in pts:
                checked += 1
                if checked > LOCATE_BUDGET:
                    print('[OneKeyV16.12] LOCATE BUDGET %d' % checked)
                    return None
                try:
                    name = comp.GetBiomeName((x, y, z), dim) or ''
                except Exception:
                    continue
                if str(name).split(':')[-1].lower() == target:
                    return (x, y, z)
            r += step
        return None

    def OnCommandOutput(self, data):
        """SetCommand(showOutput=True) 成功后在这里拿 message，解析三个数字当坐标。"""
        d = data or {}
        cmd = str(d.get('command') or '')
        msg = str(d.get('message') or '')
        hit = self.locateWait.pop(cmd, None)
        if not hit:
            # 事件的 command 字段有的版本只给命令名，做一次包含匹配兜底
            for k in list(self.locateWait.keys()):
                if 'locate' in k and ('locate' in cmd or cmd in k):
                    hit = self.locateWait.pop(k)
                    break
        if not hit:
            return
        playerId, full = hit
        import re
        nums = re.findall(r'-?\d+', msg)
        if len(nums) >= 3:
            x, y, z = int(nums[-3]), int(nums[-2]), int(nums[-1])
            self._sendToClient(playerId, EVT_LOCATE_RESULT,
                               {'biome': full, 'ok': True, 'x': x, 'y': y, 'z': z,
                                'msg': msg})
        elif len(nums) >= 2:
            # 有些版本 locate biome 只回 X/Z，Y 让客户端跳转时用安全高度
            x, z = int(nums[-2]), int(nums[-1])
            self._sendToClient(playerId, EVT_LOCATE_RESULT,
                               {'biome': full, 'ok': True, 'x': x, 'y': 80, 'z': z,
                                'msg': msg})
        else:
            self._sendToClient(playerId, EVT_LOCATE_RESULT,
                               {'biome': full, 'ok': False,
                                'msg': u'没解析到坐标：%s' % msg})

    # ---- 点坐标一键跳转 ----
    def OnTpRequest(self, data):
        d = data or {}
        playerId = d.get('playerId')
        try:
            # 仓库：SetFootPos 行为与使用 tp 命令一致，实体会瞬移到目标点
            serverApi.GetEngineCompFactory().CreatePos(playerId).SetFootPos(
                (float(d.get('x', 0)), float(d.get('y', 80)), float(d.get('z', 0))))
        except Exception:
            try:
                serverApi.GetEngineCompFactory().CreateCommand(
                    serverApi.GetLevelId()).SetCommand(
                        '/tp %s %s %s' % (d.get('x', 0), d.get('y', 80), d.get('z', 0)),
                        playerId, False)
            except Exception:
                pass

    # ---- 坐标面板预设：玩家当前位置 ----
    def OnCurrentPosRequest(self, data):
        playerId = (data or {}).get('playerId')
        x, y, z = self._playerFoot(playerId)
        self._sendToClient(playerId, EVT_CURRENT_POS_RESULT,
                           {'x': x, 'y': y, 'z': z})

    # ---- 超平坦判定（启发式：采样地表高度 + 群系是否单一） ----
    def OnDetectFlatRequest(self, data):
        playerId = (data or {}).get('playerId')
        levelId = serverApi.GetLevelId()
        x, y, z = self._playerFoot(playerId)
        dim = self._playerDim(playerId)
        # 超平坦是主世界生成器的概念，下界/末地直接返回 false
        if dim != DIM_OVERWORLD:
            self._sendToClient(playerId, EVT_FLAT_RESULT,
                               {'flat': False, 'heights': 0, 'biomeKinds': 0})
            return
        blockInfo = serverApi.GetEngineCompFactory().CreateBlockInfo(levelId)
        biomeComp = serverApi.GetEngineCompFactory().CreateBiome(levelId)
        heights, names = [], set()
        try:
            for dx in range(-FLAT_SAMPLE_RADIUS, FLAT_SAMPLE_RADIUS + 1, FLAT_SAMPLE_STEP):
                for dz in range(-FLAT_SAMPLE_RADIUS, FLAT_SAMPLE_RADIUS + 1, FLAT_SAMPLE_STEP):
                    px, pz = x + dx, z + dz
                    top = None
                    for yy in range(min(WORLD_TOP, y + 96), WORLD_BOTTOM - 1, -1):
                        bd = blockInfo.GetBlockNew((px, yy, pz), dim) or {}
                        nm = str(bd.get('name') or '')
                        if nm and 'air' not in nm.lower():
                            top = yy
                            break
                    if top is None:
                        continue
                    heights.append(top)
                    try:
                        bn = biomeComp.GetBiomeName((px, top, pz), dim)
                        if bn:
                            names.add(str(bn))
                    except Exception:
                        pass
        except Exception:
            pass
        flat = (len(heights) >= 9
                and (max(heights) - min(heights)) <= FLAT_MAX_HEIGHT_VARIANCE
                and len(names) <= 1)
        self._sendToClient(playerId, EVT_FLAT_RESULT,
                           {'flat': bool(flat), 'heights': len(heights),
                            'biomeKinds': len(names)})

    # ---- 采样世界里出现过的群系（兼容其他模组群系） ----
    def OnSampleBiomesRequest(self, data):
        playerId = (data or {}).get('playerId')
        levelId = serverApi.GetLevelId()
        dim = self._playerDim(playerId)      # 只采样玩家当前所在维度
        found = set()
        try:
            chunks = serverApi.GetEngineCompFactory().CreateChunkSource(
                levelId).GetLoadedChunks(dim) or []
            biomeComp = serverApi.GetEngineCompFactory().CreateBiome(levelId)
            for c in chunks[:256]:
                try:
                    if isinstance(c, dict):
                        a, b = int(c.get('x', c.get('chunkPosX', 0))), int(c.get('z', c.get('chunkPosZ', 0)))
                    else:
                        a, b = int(c[0]), int(c[1])
                    for dx, dy, dz in ((0, 64, 0), (8, 64, 8), (15, 64, 3), (0, 40, 0)):
                        n = biomeComp.GetBiomeName((a * CHUNK + dx, dy, b * CHUNK + dz), dim)
                        if n:
                            found.add(str(n))
                except Exception:
                    continue
        except Exception:
            pass
        self._sendToClient(playerId, EVT_SAMPLE_RESULT,
                           {'names': list(found), 'dim': dim})

    def _biomeName(self, biomeComp, pos, dim):
        """服务端 GetBiomeName(pos, dimId)：仓库 map.md 有、api-index 只收了 client 版。"""
        try:
            n = biomeComp.GetBiomeName(tuple(pos), dim)
            if n:
                return str(n)
        except Exception:
            pass
        return None

    def _oldBiomeFallback(self, p, ySurface):
        """降级：客户端采样值（按事件参数位置粗略取），再不行就返回 None。"""
        return p.get('clientBiomeName') or None

    # ---------------- 请求入口 ----------------
    def OnSummonRequest(self, data):
        try:
            p = dict(data)
        except Exception:
            return
        playerId = p.get('playerId')
        biome = str(p.get('biome') or DEFAULT_BIOME).replace('minecraft:', '')
        dim = int(p.get('dim', 0))
        rules = RuleBook(p.get('rules') or BUILTIN_RULES)

        scope = str(p.get('scope', DEFAULT_SCOPE))
        strategy = str(p.get('strategy', DEFAULT_STRATEGY))
        if scope == 'all':
            strategy = 'surface3'          # 留空 = 强制只取 3 格表层

        H = max(1, min(int(p.get('h', DEFAULT_H)), MAX_H))
        r = max(CHUNK, min(int(p.get('r', DEFAULT_R)), MAX_R))
        r = ((r + CHUNK - 1) // CHUNK) * CHUNK
        band = max(0, min(int(p.get('band', DEFAULT_BAND)), r))
        onlyMatching = bool(p.get('onlyMatching', DEFAULT_ONLY_MATCHING))

        # ---- 范围：V16 默认「起点→终点」矩形 / 旧的中心+r / 全图包围盒
        if scope == 'rect':
            # 坐标面板直接给两点，Y 也由玩家给（对应表格里的起点 XYZ / 终点 XYZ）
            x0, x1 = int(p.get('x0', 0)), int(p.get('x1', 0))
            y0, y1 = int(p.get('y0', WORLD_BOTTOM)), int(p.get('y1', WORLD_TOP))
            z0, z1 = int(p.get('z0', 0)), int(p.get('z1', 0))
            if x1 < x0: x0, x1 = x1, x0
            if y1 < y0: y0, y1 = y1, y0
            if z1 < z0: z0, z1 = z1, z0
            cx, cz = (x0 + x1) / 2, (z0 + z1) / 2
            band = 0                      # 矩形是硬范围，不做圆形羽化
            H = max(1, y1 - y0 + 1)      # 垂直跨度只作上限，实际仍按规则自动探测
        elif scope == 'all':
            box = self._loadedBoundingBox(dim)
            if not box:
                self._reply(playerId, u'没有已加载区块，无法取全部位置')
                return
            x0, x1, z0, z1 = box
            y0, y1 = WORLD_BOTTOM, WORLD_TOP
            cx, cz = (x0 + x1) / 2, (z0 + z1) / 2
            band = min(band, min((x1 - x0) / 2, (z1 - z0) / 2))
        else:
            x = int(p.get('x', 0))
            z = int(p.get('z', 0))
            x0, x1, z0, z1 = x - r, x + r, z - r, z + r
            y0, y1 = WORLD_BOTTOM, WORLD_TOP
            cx, cz = x, z

        rCore = max(0, min((x1 - x0) / 2, (z1 - z0) / 2) - band)

        game = serverApi.GetEngineCompFactory().CreateGame(serverApi.GetLevelId())
        seed = int(game.GetSeed())

        lo = (x0 - MARGIN, WORLD_BOTTOM - MARGIN, z0 - MARGIN)
        hi = (x1 + MARGIN, WORLD_TOP + MARGIN, z1 + MARGIN)
        chunkComp = serverApi.GetEngineCompFactory().CreateChunkSource(serverApi.GetLevelId())
        key = 'onekeybiome_v16_%d_%d_%d' % (dim, int(cx), int(cz))
        try:
            chunkComp.DeleteArea(key)
        except Exception:
            pass
        chunkComp.SetAddArea(key, dim, lo, hi)

        ctx = {
            'playerId': playerId, 'biome': biome, 'dim': dim,
            'x0': x0, 'x1': x1, 'y0': y0, 'y1': y1, 'z0': z0, 'z1': z1,
            'cx': cx, 'cz': cz,
            'rCore': rCore, 'band': band, 'H': H,
            'scope': scope, 'strategy': strategy,
            'changeBiome': bool(p.get('changeBiome', DEFAULT_CHANGE_BIOME)),
            'noBlocks': bool(p.get('noBlocks')),
            'onlyMatching': onlyMatching,
            'originMode': str(p.get('origin', DEFAULT_ORIGIN)),
            'direction': str(p.get('direction', DEFAULT_DIR)),
            'layerDecor': bool(p.get('layerDecor', DEFAULT_LAYER_DECOR)),
            'manualY': int(p.get('manualY', 0)),
            'ySurface': p.get('ySurface'), 'footY': p.get('footY'),
            'cellY': p.get('cellY'), 'clientBiomeName': p.get('clientBiomeName'),
            'seed': seed, 'rules': rules, 'areaKey': key,
        }

        def ready(res):
            if res.get('code') != 1:
                self._reply(playerId, u'区块加载失败，放弃')
                return
            self._onChunksReady(ctx)

        chunkComp.DoTaskOnChunkAsync(dim, lo, hi, ready)
        self._reply(playerId,
                    u'已收到：%s ｜ %s ｜ 矩形 [%d..%d] × [%d..%d] × [%d..%d] ｜ %s ｜ %s'
                    % (DIM_NAMES.get(dim, u'维度%s' % dim),
                       biome, x0, x1, y0, y1, z0, z1,
                       u'改群系类型' if ctx['changeBiome'] else u'只铺可见样式',
                       rules.summary(biome)))

    def _loadedBoundingBox(self, dim):
        try:
            comp = serverApi.GetEngineCompFactory().CreateChunkSource(serverApi.GetLevelId())
            chunks = comp.GetLoadedChunks(dim) or []
        except Exception:
            return None
        xs, zs = [], []
        for c in chunks:
            try:
                if isinstance(c, dict):
                    a, b = int(c.get('x', c.get('chunkPosX', 0))), int(c.get('z', c.get('chunkPosZ', 0)))
                else:
                    a, b = int(c[0]), int(c[1])
                xs.append(a * CHUNK)
                zs.append(b * CHUNK)
            except Exception:
                continue
        if not xs:
            return None
        x0, x1 = min(xs), max(xs) + CHUNK - 1
        z0, z1 = min(zs), max(zs) + CHUNK - 1
        # 采样列上限保护
        cols = ((x1 - x0) / CELL + 1) * ((z1 - z0) / CELL + 1)
        if cols > MAX_ALL_COLUMNS:
            cx, cz = (x0 + x1) / 2, (z0 + z1) / 2
            half = int(math.sqrt(MAX_ALL_COLUMNS) * CELL / 2)
            x0, x1, z0, z1 = cx - half, cx + half, cz - half, cz + half
        return (x0, x1, z0, z1)

    # ---------------- 起点 ----------------
    def _resolveY(self, c, blockInfo):
        x, z, dim = int(c['cx']), int(c['cz']), c['dim']
        mode = c['originMode']
        if mode == 'surface':
            y = c['ySurface']
            if y is None:
                y = self._scanSurface(x, z, dim, blockInfo)
            return int(y) + SURFACE_OFFSET
        if mode == 'foot':
            y = c['footY']
            if y is None:
                return self._scanSurface(x, z, dim, blockInfo)
            y = int(y) - 1
            try:
                if _isAir((blockInfo.GetBlockNew((x, y, z), dim) or {}).get('name')):
                    return self._scanSurface(x, z, dim, blockInfo)
            except Exception:
                pass
            return y
        if mode == 'cell':
            return int(c['cellY']) if c['cellY'] is not None else self._scanSurface(x, z, dim, blockInfo)
        return int(c['manualY'])

    def _scanSurface(self, x, z, dim, blockInfo):
        for yy in range(WORLD_TOP, WORLD_BOTTOM - 1, -1):
            try:
                if not _isAir((blockInfo.GetBlockNew((x, yy, z), dim) or {}).get('name')):
                    return yy
            except Exception:
                break
        return WORLD_BOTTOM

    # ---------------- 生成主流程 ----------------
    def _onChunksReady(self, c):
        levelId = serverApi.GetLevelId()
        blockInfo = serverApi.GetEngineCompFactory().CreateBlockInfo(levelId)
        biomeComp = serverApi.GetEngineCompFactory().CreateBiome(levelId)
        game = serverApi.GetEngineCompFactory().CreateGame(levelId)

        y = self._resolveY(c, blockInfo)
        dim, biome, seed = c['dim'], c['biome'], c['seed']
        full = biome if ':' in biome else 'minecraft:' + biome
        rules, strategy = c['rules'], c['strategy']
        rule = rules.get(biome)
        x0, x1, z0, z1 = c['x0'], c['x1'], c['z0'], c['z1']
        cx, cz, rCore, band = c['cx'], c['cz'], c['rCore'], c['band']
        prof = BIOME_PROFILES.get(biome, BIOME_PROFILES['default'])
        features = prof.get('features') or []

        # ✅ 勾上 = 连群系标签一起改；❌ 只铺可见样式，不动群系数据
        doBiome = bool(c.get('changeBiome', True))

        snap = Snapshot()
        snap.dim, snap.targetBiome, snap.areaKey = dim, full, c['areaKey']
        snap.areaBox = [x0 - MARGIN, WORLD_BOTTOM - MARGIN, z0 - MARGIN,
                        x1 + MARGIN, WORLD_TOP + MARGIN, z1 + MARGIN]
        if doBiome:
            snap.RecordInfo(biomeComp, full)
        # 记录「生成后」状态，供恢复直接写回（不必重跑世界生成）
        afterInfo = ({'snowAccumulation': [0.0, 0.0],
                      'temperature': prof['temperature'],
                      'downfall': prof['downfall'],
                      'isRain': prof['is_rain']} if doBiome else None)
        snap.SetAfter(full, afterInfo)
        if not doBiome:
            # 不改群系时，恢复也不能去刷群系标签
            snap.afterBiome = ''
        # 一旦有新生成，之前的恢复历史作废（标准 redo 语义）
        self._clearRedos()
        self.snapshot = snap       # 暂存；完成后 Push 进撤销栈并置 None

        # ---- 逐网格列：自动深度 / 仅匹配列 / 羽化概率
        step = CELL
        totalCols = ((x1 - x0) / step + 1) * ((z1 - z0) / step + 1)
        if totalCols * 16 > MAX_SNAPSHOT_POINTS:
            step = CELL * 2

        placed, colsUsed, depthMin, depthMax = 0, 0, 999, 0
        ringBatches = {}

        gx = x0
        while gx <= x1:
            gz = z0
            while gz <= z1:
                d = math.sqrt((gx - cx) ** 2 + (gz - cz) ** 2)
                p = _falloff(d, rCore, band)
                if p <= 0 and band > 0:
                    gz += step
                    continue
                if c['onlyMatching']:
                    cur = self._biomeName(biomeComp, (gx, y, gz), dim)
                    if cur and cur != full and cur.replace('minecraft:', '') != biome:
                        gz += step
                        continue

                # 该列真实深度：auto 按方块层扫描，遇空气/石头即停
                if strategy == 'fixed':
                    dLayers = max(1, c['H'])
                    if c['direction'] == 'up':
                        yLo = y if INCLUDE_SURFACE else y + 1
                        yHi = yLo + dLayers - 1
                    elif c['direction'] == 'both':
                        yLo, yHi = max(WORLD_BOTTOM, y - dLayers + 1), y + dLayers - 1
                    else:
                        yLo, yHi = max(WORLD_BOTTOM, y - dLayers + 1), y
                else:
                    dLayers = ResolveDepth(blockInfo, gx, gz, y, dim, rule, strategy, c['H'])
                    yLo, yHi = DepthRange(y, dLayers, 'down')

                depthMin = min(depthMin, dLayers)
                depthMax = max(depthMax, dLayers)
                colsUsed += 1

                # 该列的垂直采样层
                yLayers = [yHi]
                v = yHi - CELL
                while v >= yLo:
                    yLayers.append(v)
                    v -= CELL
                if yLayers[-1] != yLo:
                    yLayers.append(yLo)

                isCore = (d <= rCore)
                # ---- 快照：核心区逐点记录（撤回时按 4 格元胞还原，最精确）
                # 群系按 4x4x4 元胞存储，step=4 时正好 1:1 覆盖
                if doBiome and isCore:
                    for yy in yLayers:
                        old = self._biomeName(biomeComp, (gx, yy, gz), dim) \
                            or self._oldBiomeFallback(c, y)
                        if old:
                            snap.RecordBiome(biomeComp, (gx, yy, gz), dim, old)

                # ---- 登记群系：核心区按列体积，过渡环按概率逐点
                # ❌ 不勾「改群系类型」时整段跳过，只留下面的可见方块铺贴
                if doBiome and isCore:
                    biomeComp.SetBiomeByVolume((gx, yLo, gz), (gx + step - 1, yHi, gz + step - 1),
                                               full, dim)
                elif doBiome:
                    noise = 0.65 + 0.7 * _lowfreq(seed, gx, gz)
                    rngCell = _LCG(_mix(seed, gx // step * 7 + 1, gz // step * 13 + 3))
                    if rngCell.chance(p * min(1.0, noise)):
                        pts = [(gxi, yy, gzi)
                               for gxi in range(gx, min(gx + step, x1 + 1), CELL)
                               for gzi in range(gz, min(gz + step, z1 + 1), CELL)
                               for yy in yLayers]
                        for pt in pts:
                            old = self._biomeName(biomeComp, pt, dim) or self._oldBiomeFallback(c, y)
                            if old:
                                snap.RecordBiome(biomeComp, pt, dim, old)
                            ringBatches.setdefault(full, []).append(pt)
                gz += step
            gx += step

        # 注意：不做「整体矩形登记」——那会把过渡环里本该保留原群系的元胞也刷成目标群系。
        # 核心区已在循环里按列 SetBiomeByVolume 无缝覆盖；过渡环只登记被概率选中的点。
        for name, pts in ringBatches.items():
            for i in range(0, len(pts), BATCH):
                self.queue.append(('biome_batch', dim, name, pts[i:i + BATCH]))

        # ---- 可见植被：贴地表 y，不往深层/洞穴里长
        # V16.5：末地只改群系类型（noBlocks），不铺任何方块
        if c.get('noBlocks'):
            prof = {'trees_per_chunk': 0, 'flowers_per_chunk': 0,
                    'moss_per_chunk': 0, 'features': []}
        pxc0, pxc1 = x0 // CHUNK, x1 // CHUNK
        pzc0, pzc1 = z0 // CHUNK, z1 // CHUNK
        for ccx in range(pxc0, pxc1 + 1):
            for ccz in range(pzc0, pzc1 + 1):
                rng = _LCG(_mix(seed, ccx, ccz))
                for _ in range(prof['trees_per_chunk']):
                    px = ccx * CHUNK + rng.randint(0, CHUNK - 1)
                    pz = ccz * CHUNK + rng.randint(0, CHUNK - 1)
                    if not (x0 <= px <= x1 and z0 <= pz <= z1):
                        continue
                    if not rng.chance(_falloff(math.sqrt((px - cx) ** 2 + (pz - cz) ** 2), rCore, band)):
                        continue
                    if features:
                        self.queue.append(('feature', dim, [px, y + 1, pz],
                                           features[rng.next() % len(features)]))
                    else:
                        blocks = self._treeBlocks((px, y, pz), rng)
                        for pos, name in blocks:
                            snap.RecordBlock(blockInfo, pos, dim)      # 撤回用：原状态
                            snap.RecordAfterBlock(pos, name, 0)        # 恢复用：目标方块
                        self.queue.append(('tree', dim, blocks))
                    placed += 1

                for kind, count, yOff, nameFn in [
                    ('moss', prof['moss_per_chunk'], 0,
                     lambda rg: PALE_BLOCKS['carpet'] if rg.chance(0.6) else PALE_BLOCKS['moss']),
                    ('flower', prof['flowers_per_chunk'], 1,
                     lambda rg: PALE_BLOCKS['flower']),
                ]:
                    for _ in range(count):
                        px = ccx * CHUNK + rng.randint(0, CHUNK - 1)
                        pz = ccz * CHUNK + rng.randint(0, CHUNK - 1)
                        if not (x0 <= px <= x1 and z0 <= pz <= z1):
                            continue
                        if not rng.chance(_falloff(math.sqrt((px - cx) ** 2 + (pz - cz) ** 2), rCore, band)):
                            continue
                        pos = (px, y + yOff, pz)
                        name = nameFn(rng)
                        snap.RecordBlock(blockInfo, pos, dim)      # 撤回用：原状态
                        snap.RecordAfterBlock(pos, name, 0)        # 恢复用：目标方块
                        self.queue.append(('block', dim, [px, y + yOff, pz], name))
                        placed += 1

        # ---- 氛围（只在真改群系时动，避免 ❌ 模式污染全局天气）
        if doBiome:
            try:
                biomeComp.SetBiomeInfo(full, (0.0, 0.0), prof['temperature'],
                                       prof['downfall'], prof['is_rain'])
            except Exception:
                pass

        # ---- V16.5：水群系围栏（海洋/河流这类，不围水会往旁边灌）
        wallBlocks = 0
        if not c.get('noBlocks') and biome in WATER_BIOMES and c.get('scope') == 'rect':
            wallBlocks = self._queueWaterWall(c, snap, blockInfo)

        # 压入多级撤销栈（不再覆盖单份快照）
        snap.stamp = u'%s @(%d,%d) y%d #%d' % (
            biome, int(cx), int(cz), y, int(time.time()) % 100000)
        depth = self._pushSnap(snap)
        self.snapshot = None
        self._reply(c['playerId'],
                    u'完成登记：起点y=%d 策略=%s 列数=%d 实际深度[%d..%d]；排入%d个生成点%s。已入撤销栈（可撤回 %d 次）'
                    % (y, strategy, colsUsed, depthMin if colsUsed else 0,
                       depthMax if colsUsed else 0, placed,
                       (u'、%d 块围栏' % wallBlocks) if wallBlocks else u'', depth))

    def _queueWaterWall(self, c, snap, blockInfo):
        """给水群系围一圈石头：区域外扩 1 格，底面下 1 格做底座，再竖到水面以上 1 格。"""
        x0, x1, z0, z1 = c['x0'], c['x1'], c['z0'], c['z1']
        y0, y1 = c['y0'], c['y1']
        dim = c['dim']
        if y1 <= y0:
            return 0
        base = y0 - 1
        top = min(y1 + 1, y0 + 24)      # 墙高封顶 24，别把整根柱子铺满
        cols = []
        for x in range(x0 - 1, x1 + 2):
            cols.append((x, z0 - 1))
            cols.append((x, z1 + 1))
        for z in range(z0, z1 + 1):
            cols.append((x0 - 1, z))
            cols.append((x1 + 1, z))
        total = len(cols) * (top - base + 1)
        if total > 6000:
            print('[OneKeyV16.12] WALL SKIP too big %d blocks' % total)
            return 0
        items = []
        for (x, z) in cols:
            for y in range(base, top + 1):
                items.append(((x, y, z), 'minecraft:stone'))
        for i in range(0, len(items), 64):
            chunk = items[i:i + 64]
            for pos, name in chunk:
                try:
                    snap.RecordBlock(blockInfo, pos, dim)
                    snap.RecordAfterBlock(pos, name, 0)
                except Exception:
                    pass
            self.queue.append(('block_batch', dim, chunk))
        print('[OneKeyV16.12] WALL queued %d blocks (%d cols)' % (len(items), len(cols)))
        return len(items)

    def _treeBlocks(self, base, rng):
        x, y, z = base
        out = []
        h = rng.randint(4, 6)
        for i in range(1, h + 1):
            out.append(((x, y + i, z), PALE_BLOCKS['log']))
        top = y + h
        for dx in range(-2, 3):
            for dz in range(-2, 3):
                if abs(dx) == 2 and abs(dz) == 2:
                    continue
                if rng.chance(0.15):
                    continue
                out.append(((x + dx, top, z + dz), PALE_BLOCKS['leaves']))
        for dx in range(-1, 2):
            for dz in range(-1, 2):
                out.append(((x + dx, top + 1, z + dz), PALE_BLOCKS['leaves']))
        if rng.chance(0.25):
            out.append(((x, y + h - 1, z), PALE_BLOCKS['heart']))
        return out

    # ---------------- 多级撤销栈 + 恢复栈 ----------------
    def OnUndoRequest(self, data):
        """count=1 逐次回退；count='all' 全部撤回。撤回的快照压进恢复栈。"""
        d = data or {}
        playerId = d.get('playerId')
        count = d.get('count', 1)
        print('[OneKeyV16.12] UNDO REQ player=%s count=%s depth=%d'
              % (playerId, count, self._depth()))

        # 只丢弃未放完的「生成类」任务；已弹出快照的还原/恢复任务保留，
        # 新任务排在它们后面，保证严格 LIFO 不交错。
        dropped = self._dropPendingGenerate()

        want = MAX_UNDO_ALL if count == 'all' else max(1, min(int(count), MAX_UNDO_STACK))
        jobs = []
        undone = 0
        labels = []
        areaKeys = []
        for _ in range(want):
            snap = self._popSnap()
            if not snap:
                break
            jobs.extend(snap.BuildUndoJobs())
            labels.append(snap.stamp or snap.targetBiome)
            if snap.areaKey:
                areaKeys.append(snap.areaKey)
            # 撤回去的这条进恢复栈，误撤可以救回来
            self._pushRedo(snap)
            undone += 1

        if undone == 0:
            self._reply(playerId, u'撤销栈为空，没有可撤回的生成')
            return

        # 常加载区必须等还原任务全部跑完再删，否则中途区块卸载会导致还原失败
        for k in areaKeys:
            jobs.append(('delete_area', k))
        self.queue.extend(jobs)
        self.snapshot = None
        depth, label = self._stackInfo()
        self._reply(playerId,
                    u'撤回 %d 次（%s）：丢弃%d个未放完生成任务，排入%d项还原；可撤回%d次 / 可恢复%d次'
                    % (undone, u' / '.join(labels[:2]), dropped, len(jobs),
                       depth, self._redoDepth()),
                    stack=(depth, label))

    def OnRedoRequest(self, data):
        """count=1 恢复一次；count='all' 全部恢复。重新应用后压回撤销栈。"""
        d = data or {}
        playerId = d.get('playerId')
        count = d.get('count', 1)
        print('[OneKeyV16.12] REDO REQ player=%s count=%s redo=%d'
              % (playerId, count, self._redoDepth()))

        dropped = self._dropPendingGenerate()
        want = MAX_REDO_ALL if count == 'all' else max(1, min(int(count), MAX_REDO_STACK))
        jobs = []
        setups = []
        redone = 0
        labels = []
        for _ in range(want):
            snap = self._popRedo()
            if not snap:
                break
            # 撤回时删掉的常加载区要先重建，否则 SetBlockNew 对未加载区块无效
            if snap.areaKey and snap.areaBox:
                b = snap.areaBox
                setups.append(('add_area', snap.areaKey, snap.dim,
                               (b[0], b[1], b[2]), (b[3], b[4], b[5])))
            jobs.extend(snap.BuildRedoJobs())
            labels.append(snap.stamp or snap.afterBiome)
            # 恢复等于又生成了一次，要能再撤回它
            self._pushSnap(snap)
            redone += 1

        if redone == 0:
            self._reply(playerId, u'没有可恢复的生成（还没撤回过东西）')
            return

        self.queue.extend(setups + jobs)
        depth, label = self._stackInfo()
        self._reply(playerId,
                    u'已恢复 %d 次（%s）：丢弃%d个未放完生成任务，排入%d项重新应用；可撤回%d次 / 可恢复%d次'
                    % (redone, u' / '.join(labels[:2]), dropped, len(jobs),
                       depth, self._redoDepth()),
                    stack=(depth, label))

    def OnClearStack(self, data):
        """只清空撤销 + 恢复历史、不改动世界。"""
        n, m = self._depth(), self._redoDepth()
        self._clearSnaps()
        self._reply((data or {}).get('playerId'),
                    u'已清空 %d 条撤销记录、%d 条恢复记录（世界不会被改动）'
                    % (n, m), stack=(0, u'无'))

    # ---------------- 分帧消费（生成 + 撤回共用） ----------------
    def OnTick(self):          # 补丁：OnScriptTickServer 事件参数栏为「无」
        if not self.queue:
            return
        levelId = serverApi.GetLevelId()
        game = serverApi.GetEngineCompFactory().CreateGame(levelId)
        blockInfo = serverApi.GetEngineCompFactory().CreateBlockInfo(levelId)
        biomeComp = serverApi.GetEngineCompFactory().CreateBiome(levelId)

        for _ in range(min(TICK_BUDGET, len(self.queue))):
            job = self.queue.pop(0)
            kind = job[0]
            try:
                if kind == 'biome_batch':
                    _, dim, name, pts = job
                    biomeComp.SetBiomeByPosList(pts, name, dim)
                elif kind == 'biome_list':
                    _, dim, pts, name = job
                    biomeComp.SetBiomeByPosList(pts, name, dim)
                elif kind == 'biome_volume':
                    _, dim, p0, p1, name = job
                    biomeComp.SetBiomeByVolume(p0, p1, name, dim)
                elif kind == 'biome_info':
                    _, name, info = job
                    Snapshot.RestoreBiomeInfo(biomeComp, name, info)
                elif kind == 'feature':
                    _, dim, pos, name = job
                    game.PlaceFeature(name, dim, tuple(pos))
                elif kind == 'tree':
                    _, dim, blocks = job
                    for pos, name in blocks:
                        blockInfo.SetBlockNew(pos, {'name': name, 'aux': 0}, 0, dim, True, True)
                elif kind == 'block':
                    _, dim, pos, name = job
                    blockInfo.SetBlockNew(tuple(pos), {'name': name, 'aux': 0}, 0, dim, True, True)
                elif kind == 'block_batch':
                    _, dim, items = job
                    for pos, name in items:
                        blockInfo.SetBlockNew(tuple(pos), {'name': name, 'aux': 0}, 0, dim, True, True)
                elif kind == 'undo_block' or kind == 'redo_block':
                    _, dim, pos, bd = job
                    blockInfo.SetBlockNew(tuple(pos), bd, 0, dim, True, True)
                elif kind == 'add_area':
                    _, key, dim, lo, hi = job
                    serverApi.GetEngineCompFactory().CreateChunkSource(
                        levelId).SetAddArea(key, dim, tuple(lo), tuple(hi))
                elif kind == 'delete_area':
                    _, key = job
                    serverApi.GetEngineCompFactory().CreateChunkSource(
                        levelId).DeleteArea(key)
            except Exception:
                pass

    def Destroy(self):
        self.queue = []
