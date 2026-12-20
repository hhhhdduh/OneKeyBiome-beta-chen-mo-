# -*- coding: utf-8 -*-
# V16 客户端：四屏注册、群系目录、定位/跳转/超平坦/采样、矩形生成
# Python 2 (ModSDK 3.x)
import math
import time
import mod.client.extraClientApi as clientApi

from v16Config import *
from v16BiomeCatalog import BiomeCatalog

ClientSystem = clientApi.GetClientSystemCls()


class OneKeyClientSystem(ClientSystem):

    def __init__(self, namespace, systemName):
        ClientSystem.__init__(self, namespace, systemName)
        self.uiReady = False
        self.catalog = None
        self.selected = DEFAULT_BIOME       # 当前在浏览器里选中的群系
        self.pendingBiome = DEFAULT_BIOME   # 长按菜单 / 坐标面板正在操作的群系
        self.lastLocate = None              # {'biome','x','y','z','ok','msg'}
        self.coordPreset = None             # 玩家当前位置
        # ---- V16 三维度 ----
        self.currentDim = DIM_OVERWORLD     # 玩家真实所在维度
        self.priorityDim = DIM_OVERWORLD    # 下拉菜单选中的「优先展示」维度
        self.dropdownOpen = False

        self.ListenForEvent(clientApi.GetEngineNamespace(),
                            clientApi.GetEngineSystemName(),
                            'UiInitFinished', self, self.OnUiInitFinished)
        # 玩家自己走进下界/末地时，列表自动跟着切
        self.ListenForEvent(clientApi.GetEngineNamespace(),
                            clientApi.GetEngineSystemName(),
                            'DimensionChangeFinishClientEvent',
                            self, self.OnDimChanged)
        # V16.12：键鼠快捷键 Alt+S 开面板 / Alt+D 撤回 / Alt+F 恢复
        self._altDown = False
        self.ListenForEvent(clientApi.GetEngineNamespace(),
                            clientApi.GetEngineSystemName(),
                            'OnKeyPressInGame', self, self.OnKeyPress)
        for ev, cb in [
            (EVT_RESULT, self.OnResult),
            (EVT_LOCATE_RESULT, self.OnLocateResult),
            (EVT_CURRENT_POS_RESULT, self.OnCurrentPosResult),
            (EVT_FLAT_RESULT, self.OnFlatResult),
            (EVT_SAMPLE_RESULT, self.OnSampleResult),
            (EVT_DIM_RESULT, self.OnDimResult),
        ]:
            self.ListenForEvent(MOD_NAMESPACE, SERVER_SYSTEM, ev, self, cb)

    # ---------------- V16 逐帧驱动 ----------------
    # 第三条：动画由 ScreenNode.Update() 官方逐帧钩子在各自 UI 内部驱动
    # （UI界面.md：Update「客户端每帧调用，1秒有30帧」，参数无）。
    # 不再经过 uiReady -> GetUI -> 广播 这条可断链路。
    # ---------------- 三维度 ----------------
    def ReadCurrentDim(self):
        """仓库：CreateGame(levelId).GetCurrentDimension() → int，切维度中返回 -1。"""
        try:
            comp = clientApi.GetEngineCompFactory().CreateGame(clientApi.GetLevelId())
            d = comp.GetCurrentDimension()
            if isinstance(d, int) and d >= 0:
                self.currentDim = d
        except Exception:
            pass
        return self.currentDim

    def OnDimChanged(self, args):
        """玩家自己进传送门也要「在哪个维度就优先展示哪个维度」。"""
        self.ReadCurrentDim()
        self.SetPriorityDim(self.currentDim)
        # V16.1 修 BUG-3：玩家死亡/换维度时引擎会先把 hud_screen 出栈，
        # 实机日志里 OnPopScreenAfter hud_screen 就出现在本事件之后（game.jsonl:2868）。
        # V16 在本事件里同步 CreateUI，新建的 HUD 被紧接着的出栈动作一起干掉，
        # 于是「recreate」打了一行日志、HUD 还是没了。
        # 现在不在事件里同步重建，延后 0.8s 再查；查不到才重建，重建后必须验证。
        self._ensureHud('dim change', 0, delayMs=HUD_RETRY_MS)

    def _addTimer(self, ms, func):
        """官方单次计时器（GameComponent.AddTimer，单位秒）。"""
        try:
            comp = clientApi.GetEngineCompFactory().CreateGame(clientApi.GetLevelId())
            comp.AddTimer(float(ms) / 1000.0, func)
            return True
        except Exception as e:
            print('[OneKeyV16.12] TIMER FAILED %s' % e)
            return False

    def _ensureHud(self, reason, attempt=0, delayMs=0):
        """HUD 实例健康检查：缺了才重建，重建后必须再查一次，不许只打一行 recreate。"""
        if delayMs:
            self._addTimer(delayMs, lambda: self._ensureHud(reason, attempt))
            return False
        if self._ui(UI_HUD_KEY):
            if attempt:
                print('[OneKeyV16.12] HUD OK after %d retry (%s)' % (attempt, reason))
            return True
        if attempt >= HUD_RETRY_MAX:
            print('[OneKeyV16.12] HUD CREATE FAILED %d tries (%s)'
                  % (HUD_RETRY_MAX, reason))
            return False
        print('[OneKeyV16.12] HUD missing (%s) -> create try=%d' % (reason, attempt + 1))
        if attempt:
            # 上一轮 CreateUI 没成，先补注册再建（UI 系统可能刚重建过）
            self._registerUIs()
        try:
            clientApi.CreateUI(MOD_NAMESPACE, UI_HUD_KEY, {'isHud': 1})
        except Exception as e:
            print('[OneKeyV16.12] HUD CREATEUI EXC %s' % e)
        # 本帧 CreateUI 只是入队，实例要下一帧才拿得到，所以隔一会儿再验
        self._addTimer(HUD_RETRY_MS, lambda: self._ensureHud(reason, attempt + 1))
        return False

    def SetPriorityDim(self, dim):
        if dim not in DIM_ORDER:
            return
        self.priorityDim = int(dim)
        for key in (UI_BROWSER_KEY, UI_HUD_KEY):
            node = self._ui(key)
            if node and hasattr(node, 'SetDim'):
                try:
                    node.SetDim(self.priorityDim, self.currentDim)
                except Exception:
                    pass
        node = self._ui(UI_BROWSER_KEY)
        if node and getattr(node, '_ready', False) and hasattr(node, 'Rebuild'):
            node.Rebuild()
        self._setStatus(u'优先展示：%s ｜ 当前所在：%s'
                        % (DIM_NAMES.get(self.priorityDim, u'?'),
                           DIM_NAMES.get(self.currentDim, u'?')))

    def SwitchDim(self, dim):
        """真的把玩家传到那个维度（下拉里的「前往该维度」）。"""
        if dim not in DIM_ORDER:
            return
        d = self.CreateEventData()
        d['playerId'] = clientApi.GetLocalPlayerId()
        d['dim'] = int(dim)
        self.NotifyToServer(EVT_SWITCH_DIM, d)
        self._setStatus(u'正在前往 %s…' % DIM_NAMES.get(dim, u'?'))

    def OnDimResult(self, data):
        self._setStatus(str(data.get('msg') or u''))
        self.ReadCurrentDim()
        self.SetPriorityDim(self.currentDim)

    # ---------------- UI 生命周期 ----------------
    def OnUiInitFinished(self, args):
        self.catalog = BiomeCatalog()
        # V16.3 修：注册必须「每次都做」。
        # 实机 session-f3e42463：换维度后引擎重发 UiInitFinished，HUD 已销毁，
        # 我们 4 次 CreateUI 全失败（HUD CREATE FAILED 4 tries）—— 因为 uiReady
        # 仍是 True，没有重新 RegisterUI，注册信息随 UI 系统重建一起没了。
        # RegisterUI 同一 UI 重复注册是安全的（幂等），这里不再用 uiReady 挡。
        self._registerUIs()
        self.uiReady = True
        hud = self._ui(UI_HUD_KEY)
        if not hud:
            # V16.1：UiInitFinished 触发时引擎自己的界面栈还没建完（实机 2615 行
            # 之后再没有 PATHS[HUD]，说明那次 CreateUI 静默失败）。
            # 改为「立即建 + 0.8s 后验证 + 最多重试 4 次」，失败一定打 HUD CREATE FAILED。
            self._ensureHud('UiInitFinished', 0)
        # 进世界就采样一次，模组群系才能进列表
        self.RequestSample()

    def _registerUIs(self):
        for key, cls, defn in [
            (UI_HUD_KEY, UI_HUD_CLS, UI_HUD_DEF),
            (UI_BROWSER_KEY, UI_BROWSER_CLS, UI_BROWSER_DEF),
            (UI_LONG_KEY, UI_LONG_CLS, UI_LONG_DEF),
            (UI_COORD_KEY, UI_COORD_CLS, UI_COORD_DEF),
        ]:
            try:
                clientApi.RegisterUI(MOD_NAMESPACE, key, cls, defn)
            except Exception as e:
                print('[OneKeyV16.12] REGISTER FAILED key=%s err=%s' % (key, e))
        print('[OneKeyV16.12] UIs registered')

    def _ui(self, key):
        try:
            return clientApi.GetUI(MOD_NAMESPACE, key)
        except Exception:
            return None

    def OpenBrowser(self):
        if self.uiReady:
            self.ReadCurrentDim()
            self.priorityDim = self.currentDim      # 打开就优先展示玩家所在维度
            clientApi.PushScreen(MOD_NAMESPACE, UI_BROWSER_KEY)
            # V16.1 修 BUG-1：删掉 PushScreen 后立刻 PlayOpen/SetDim/Rebuild。
            # 实机日志证明此刻控件树还没挂载（game.jsonl:941~996 全是
            # can not find ui control，997 才是 OnHandlePushScreen browser），
            # 三次调用全部空转，而且 PlayOpen 是第二处重复调用。
            # 入场动画 / 绑定 / 建行改由 BrowserScreen._ensureReady() 挂载后做一次。
            self.RequestSample()

    def CloseBrowser(self):
        # V16.4：改成立即 SetRemove，不再走 PlayClose 的「延时回调再销毁」。
        # 实机 session-90075ea6 在「长按菜单点生成 → 关菜单 → 立刻开坐标面板」时闪退，
        # 时间点正好压在延时 SetRemove（0.22s）与 PushScreen 重叠处 —— 先去掉这个竞态。
        try:
            node = clientApi.GetUI(MOD_NAMESPACE, UI_BROWSER_KEY)
            if node:
                node.SetRemove()
        except Exception as e:
            print('[OneKeyV16.12] CloseBrowser FAILED %s' % e)

    def OpenLongPress(self, bid):
        self.pendingBiome = bid
        clientApi.PushScreen(MOD_NAMESPACE, UI_LONG_KEY)
        # V16.1：PushScreen 后控件未挂载，PlayOpen/SetBiome 全部空转且 mask 报错。
        # 长按菜单在 _ensureReady() 挂载后自己从 sys.pendingBiome 取目标群系。

    def CloseLongPress(self):
        # V16.4：改成立即 SetRemove，不再走 PlayClose 的「延时回调再销毁」。
        # 实机 session-90075ea6 在「长按菜单点生成 → 关菜单 → 立刻开坐标面板」时闪退，
        # 时间点正好压在延时 SetRemove（0.22s）与 PushScreen 重叠处 —— 先去掉这个竞态。
        try:
            node = clientApi.GetUI(MOD_NAMESPACE, UI_LONG_KEY)
            if node:
                node.SetRemove()
        except Exception as e:
            print('[OneKeyV16.12] CloseLongPress FAILED %s' % e)

    def OpenCoord(self, bid):
        self.pendingBiome = bid
        clientApi.PushScreen(MOD_NAMESPACE, UI_COORD_KEY)
        # V16.1：同上，PlayOpen/SetBiome 挪到挂载后。这里只先把玩家当前位置
        # 拿到 coordPreset，挂载后 ApplyPreset 才有数可填。
        self.RequestCurrentPos()

    def CloseCoord(self):
        # V16.4：改成立即 SetRemove，不再走 PlayClose 的「延时回调再销毁」。
        # 实机 session-90075ea6 在「长按菜单点生成 → 关菜单 → 立刻开坐标面板」时闪退，
        # 时间点正好压在延时 SetRemove（0.22s）与 PushScreen 重叠处 —— 先去掉这个竞态。
        try:
            node = clientApi.GetUI(MOD_NAMESPACE, UI_COORD_KEY)
            if node:
                node.SetRemove()
        except Exception as e:
            print('[OneKeyV16.12] CloseCoord FAILED %s' % e)

    # ---------------- 回执 ----------------
    def _setStatus(self, text, key=UI_BROWSER_KEY):
        node = self._ui(key)
        if node and hasattr(node, 'SetStatus'):
            try:
                node.SetStatus(text)
            except Exception:
                pass

    def _setStackInfo(self, data):
        for key in (UI_BROWSER_KEY, UI_HUD_KEY):
            node = self._ui(key)
            if node and hasattr(node, 'SetStackInfo'):
                try:
                    node.SetStackInfo(int(data.get('stack', 0) or 0),
                                      str(data.get('top') or u'无'),
                                      int(data.get('redo', 0) or 0),
                                      str(data.get('redoTop') or u'无'))
                except Exception:
                    pass

    def OnResult(self, data):
        text = str(data.get('text') or '')
        self._awaitWhat = None      # 回执到了，取消超时告警
        print('[OneKeyV16.12] RESULT %s' % text)
        self._setStatus(text)
        self._setStatus(text, UI_COORD_KEY)
        self._setStackInfo(data)

    # ---------------- 世界采样（兼容其他模组群系） ----------------
    def RequestSample(self):
        d = self.CreateEventData()
        d['playerId'] = clientApi.GetLocalPlayerId()
        self.NotifyToServer(EVT_SAMPLE_BIOMES, d)

    def OnSampleResult(self, data):
        names = data.get('names') or []
        if self.catalog:
            n = self.catalog.AddSampled(names)
            if n:
                node = self._ui(UI_BROWSER_KEY)
                if node and hasattr(node, 'Rebuild'):
                    node.Rebuild()

    # ---------------- 超平坦判定 ----------------
    def RequestFlat(self):
        # 超平坦是主世界生成器的概念，下界/末地不判
        if self.currentDim != DIM_OVERWORLD:
            self.isFlat = False
            node = self._ui(UI_BROWSER_KEY)
            if node and hasattr(node, 'SetFlat'):
                node.SetFlat(False)
            return
        d = self.CreateEventData()
        d['playerId'] = clientApi.GetLocalPlayerId()
        self.NotifyToServer(EVT_DETECT_FLAT, d)

    def OnFlatResult(self, data):
        self.isFlat = bool(data.get('flat')) and self.currentDim == DIM_OVERWORLD
        node = self._ui(UI_BROWSER_KEY)
        if node and hasattr(node, 'SetFlat'):
            node.SetFlat(self.isFlat)

    # ---------------- 定位最近群系坐标 ----------------
    def RequestLocate(self, bid):
        self.selected = bid
        # V16.10：去掉「超平坦就直接拒绝定位」的短路。
        # 实机 session-8a3645a8 里点了十几次群系名，服务端一条 LOCATE REQ 都没收到 ——
        # 因为这里被 isFlat 挡住了。普通平原的采样高度本来就一致，这个判据会误判，
        # 而且定位现在是服务端自己扫，扫不到会明确回「附近没扫到」，不需要提前拦。
        node = self._ui(UI_BROWSER_KEY)
        if node and hasattr(node, 'ShowDetail'):
            node.ShowDetail(bid, {'biome': bid, 'ok': False, 'msg': u'正在查找最近坐标…'})
        d = self.CreateEventData()
        d['playerId'] = clientApi.GetLocalPlayerId()
        d['biome'] = str(bid)
        d['dim'] = int(self.currentDim)      # V16.7：服务端按维度扫群系
        self.NotifyToServer(EVT_LOCATE, d)
        if self.priorityDim != self.currentDim:
            self._setStatus(u'提示：定位按玩家【当前所在维度】执行；想查%s的群系，先点「前往该维度」'
                            % DIM_NAMES.get(self.priorityDim, u'该维度'))
        else:
            self._setStatus(u'正在按种子查找 %s 的最近坐标…' % bid)

    def OnLocateResult(self, data):
        res = {
            'biome': str(data.get('biome') or self.selected),
            'ok': bool(data.get('ok')),
            'x': data.get('x'), 'y': data.get('y'), 'z': data.get('z'),
            'msg': str(data.get('msg') or ''),
        }
        self.lastLocate = res
        node = self._ui(UI_BROWSER_KEY)
        if node and hasattr(node, 'ShowDetail'):
            node.ShowDetail(res['biome'], res)

    def RequestTp(self, x, y, z):
        d = self.CreateEventData()
        d['playerId'] = clientApi.GetLocalPlayerId()
        d['x'] = int(x); d['y'] = int(y); d['z'] = int(z)
        self.NotifyToServer(EVT_TP, d)
        self._setStatus(u'已跳转到 (%s, %s, %s)' % (x, y, z))

    # ---------------- 玩家当前位置（坐标面板预设） ----------------
    def RequestCurrentPos(self):
        d = self.CreateEventData()
        d['playerId'] = clientApi.GetLocalPlayerId()
        self.NotifyToServer(EVT_CURRENT_POS, d)

    def OnCurrentPosResult(self, data):
        self.coordPreset = [int(data.get('x', 0)), int(data.get('y', 64)), int(data.get('z', 0))]
        node = self._ui(UI_COORD_KEY)
        if node and hasattr(node, 'ApplyPreset'):
            node.ApplyPreset(self.coordPreset)

    # ---------------- 置顶 ----------------
    def TogglePin(self, bid):
        if not self.catalog:
            return u'目录未就绪'
        act = self.catalog.TogglePin(bid)
        node = self._ui(UI_BROWSER_KEY)
        if node and hasattr(node, 'Rebuild'):
            node.Rebuild()
        return act

    # ---------------- 规则摘要 ----------------
    def RuleSummary(self, bid):
        from v16Rules import RuleBook
        import json as _json
        try:
            d = clientApi.GetModConfigJson(RULES_PATH)
        except Exception:
            d = None
        short = str(bid).split(':')[-1]
        try:
            return RuleBook(d or BUILTIN_RULES).summary(short)
        except Exception:
            return u'规则：内置表'

    # ---------------- 动作转发 ----------------
    def Undo(self, count=1):
        d = self.CreateEventData()
        d['playerId'] = clientApi.GetLocalPlayerId()
        d['count'] = 'all' if count == 'all' else int(count)
        self.NotifyToServer(EVT_UNDO, d)
        self._awaitReply(u'撤回')

    def Redo(self, count=1):
        d = self.CreateEventData()
        d['playerId'] = clientApi.GetLocalPlayerId()
        d['count'] = 'all' if count == 'all' else int(count)
        self.NotifyToServer(EVT_REDO, d)
        self._awaitReply(u'恢复')

    # ---------------- V16.12：键鼠快捷键 ----------------
    # 本地 `事件/控制.md:363` OnKeyPressInGame：key/isDown 都是字符串，
    # KeyBoardType 里 KEY_MENU(Alt)=18、KEY_S=83、KEY_D=68、KEY_F=70。
    # 这里只是把按键转成已有的三个入口（OpenBrowser / Undo / Redo），没有新逻辑。
    def OnKeyPress(self, args):
        try:
            key = str((args or {}).get('key'))
            down = str((args or {}).get('isDown')) == '1'
        except Exception:
            return
        if key == '18':                 # Alt
            self._altDown = down
            return
        if not down or not getattr(self, '_altDown', False):
            return
        if key == '83':                 # S
            print('[OneKeyV16.12] HOTKEY Alt+S -> OpenBrowser')
            self.OpenBrowser()
        elif key == '68':               # D
            print('[OneKeyV16.12] HOTKEY Alt+D -> Undo')
            self.Undo(1)
        elif key == '70':               # F
            print('[OneKeyV16.12] HOTKEY Alt+F -> Redo')
            self.Redo(1)

    # ---------------- 回执超时（V16.3） ----------------
    # 实机：点两次撤回/恢复后一直停在「正在请求…」，连失败都没有。
    # 服务端 OnUndoRequest 明明有「撤销栈为空」的回复，说明回执没到客户端。
    # 这里加超时兜底：3 秒没收到 EVT_RESULT 就明确报「服务端没回执」，不再无限等。
    def _awaitReply(self, what):
        self._awaitWhat = what
        self._awaitAt = time.time()
        self._addTimer(REPLY_TIMEOUT_MS, self._checkReply)

    def _checkReply(self):
        what = getattr(self, '_awaitWhat', None)
        if not what:
            return
        if time.time() - getattr(self, '_awaitAt', 0) < REPLY_TIMEOUT_MS / 1000.0 - 0.05:
            return
        self._awaitWhat = None
        print('[OneKeyV16.12] REPLY TIMEOUT %s' % what)
        self._setStatus(u'%s请求发出 3 秒没有回执：服务端没响应（先看 server 日志里有没有 UNDO REQ）' % what)

    def QueryStack(self):
        d = self.CreateEventData()
        d['playerId'] = clientApi.GetLocalPlayerId()
        self.NotifyToServer(EVT_QUERY_STACK, d)

    def ClearStack(self):
        d = self.CreateEventData()
        d['playerId'] = clientApi.GetLocalPlayerId()
        self.NotifyToServer(EVT_CLEAR_STACK, d)

    def SubmitRect(self, params):
        """坐标面板点「生成」后提交：起点/终点 XYZ + 是否改群系类型。"""
        d = self.CreateEventData()
        d['playerId'] = clientApi.GetLocalPlayerId()
        try:
            rules = clientApi.GetModConfigJson(RULES_PATH)
        except Exception:
            rules = None
        d['rules'] = rules or dict(BUILTIN_RULES)
        for k, v in params.items():
            d[k] = list(v) if isinstance(v, tuple) else v
        self.NotifyToServer(EVT_SUMMON, d)
