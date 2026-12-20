# -*- coding: utf-8 -*-
# V16 UI：可拖动 HUD(3按钮) / 滑动群系选择器 / 详情 / 长按二级菜单 / 矩形坐标面板
# Python 2 (ModSDK 3.x)
import math
import time
import mod.client.extraClientApi as clientApi

from v16Config import *

ScreenNode = clientApi.GetScreenNodeCls()

HUD_PANEL_SIZE = (72, 80)     # 与 hud json 的 hud_panel 一致（V16.5 压缩后）

SAFEZONE = ('variables_button_mappings_and_controls/safezone_screen_matrix/'
            'inner_matrix/safezone_screen_panel/root_screen_panel')

PATHS = {
    # V16 新增
    'mask':           '/mask',
    'coord_dir':      '/box/coord_dir',
    'coord_h':        '/box/coord_h',
    'coord_h_hint':   '/box/coord_h_hint',
    # HUD
    'hud_panel':      '/hud_panel',
    'hud_close':      '/hud_panel/hud_close',
    'hud_restore':    '/hud_panel/hud_restore',
    'browser_panel':  '/panel',
    'long_panel':     '/menu',
    'coord_panel':    '/box',
    'hud_drag':       '/hud_panel/hud_drag',
    'hud_open':       '/hud_panel/hud_open',
    'hud_undo':       '/hud_panel/hud_undo',
    'hud_redo':       '/hud_panel/hud_redo',
    'cd_hud_undo':    '/hud_panel/cd_hud_undo',
    'cd_hud_redo':    '/hud_panel/cd_hud_redo',
    'hud_status':     '/hud_panel/hud_status',
    # 浏览器：三维度下拉（可折叠 / 可展开）
    'dim_dropdown':   '/panel/dim_dropdown',
    'dim_menu':       '/panel/dim_menu',
    'dim_opt_0':      '/panel/dim_menu/dim_opt_0',
    'dim_opt_1':      '/panel/dim_menu/dim_opt_1',
    'dim_opt_2':      '/panel/dim_menu/dim_opt_2',
    'dim_goto':       '/panel/dim_goto',
    'dim_hint':       '/panel/dim_hint',
    # 浏览器
    'browser_search': '/panel/search_edit',
    'browser_scroll': '/panel/scroll',
    # 文档 UI控件.md「特别注意」：$touch=true 时手机端固定为 touch_path
    'browser_content': ('/panel/scroll/scroll_touch/scroll_view/panel/'
                        'background_and_viewport/scrolling_view_port/scrolling_content'),
    'row_template':   ('/panel/scroll/scroll_touch/scroll_view/panel/'
                       'background_and_viewport/scrolling_view_port/'
                       'scrolling_content/row_template'),
    'detail_title':   '/panel/detail_title',
    'detail_ns':      '/panel/detail_ns',
    'detail_locate':  '/panel/detail_locate',
    'detail_tp':      '/panel/detail_tp',
    'detail_rule':    '/panel/detail_rule',
    'browser_stack':  '/panel/browser_stack',
    'browser_status': '/panel/browser_status',
    'browser_close':  '/panel/browser_close',
    # 长按二级菜单
    'long_title':     '/menu/long_title',
    'long_pin':       '/menu/long_pin',
    'long_generate':  '/menu/long_generate',
    'cd_long_generate': '/menu/cd_long_generate',
    'long_cancel':    '/menu/long_cancel',
    # 坐标面板
    'coord_title':    '/box/coord_title',
    'coord_sx':       '/box/sx_edit', 'coord_sy': '/box/sy_edit', 'coord_sz': '/box/sz_edit',
    'coord_ex':       '/box/ex_edit', 'coord_ey': '/box/ey_edit', 'coord_ez': '/box/ez_edit',
    'coord_preset':   '/box/coord_preset',
    'coord_switch':   '/box/coord_switch',
    'coord_switch_lbl': '/box/coord_switch_lbl',
    'coord_generate': '/box/coord_generate',
    'cd_coord_generate': '/box/cd_coord_generate',
    'coord_close':    '/box/coord_close',
    'coord_status':   '/box/coord_status',
}


# V16.6：这些 key 在 JSON 里是 button，文字在它的 btn_label 子控件里。
# 之前 _setText 靠「先试 /btn_label、再试本体、再看有没有 default 子控件」去猜，
# 每次写文字都往引擎里打 2~3 条 can not find ui control（实机一份日志 166 条）。
# 直接列表判定，一次到位。
BUTTON_KEYS = set([
    'browser_close', 'dim_dropdown', 'dim_goto', 'detail_tp',
    'dim_opt_0', 'dim_opt_1', 'dim_opt_2',
    'hud_drag', 'hud_open', 'hud_undo', 'hud_redo', 'hud_close', 'hud_restore',
    'long_pin', 'long_generate', 'long_cancel',
    'coord_preset', 'coord_switch', 'coord_generate', 'coord_close', 'coord_dir',
])


class _BaseScreen(ScreenNode):

    # ---- V16.12（测试版）：改用官方「控件属性动画」 ----
    # 文档：mcguide/18-界面与交互/19-控件属性动画.md（+ API：SetAnimation/PlayAnimation/StopAnimation）
    # 动画块写在各自 UI JSON 的命名空间顶层（anim_mask_in / anim_panel_in /
    # anim_panel_size / anim_title_in），这里只负责挂载后 SetAnimation 播放。
    # 注意文档那条：挂了 size/offset 动画的控件，运行期改要用 SetFullSize/SetFullPosition，
    # 不要再 SetSize/SetPosition（这几个面板运行期不改尺寸/位置，安全）。
    _ANIM_NS = ''

    def _playAnim(self, ctrl, prop, animName):
        if not ctrl or not self._ANIM_NS:
            return False
        try:
            ok = ctrl.SetAnimation(prop, self._ANIM_NS, animName, True)
            print('[OneKeyV16.12] ANIM %s.%s ok=%s' % (prop, animName, ok))
            return bool(ok)
        except Exception as e:
            print('[OneKeyV16.12] ANIM FAILED %s.%s err=%s' % (prop, animName, e))
            return False

    def PlayOpen(self):
        """子类覆盖：界面出现时的入场动画。"""
        pass

    def Destroy(self):
        """仓库 ScreenNode 生命周期：UI 销毁时调用。RAII 清理动画与回调引用。
        动态行回调没有显式解绑接口（仓库未收录 RemoveTouch*），
        RemoveChildControl 之后是否随控件回收需实机确认 —— 这里只做能做的清理。"""
        self.pending = None

    def _ctrl(self, path):
        c = self.GetBaseUIControl(path)
        return c if c else self.GetBaseUIControl(SAFEZONE + path)

    def _path(self, key):
        # V16.1 修：V16 按「当前能不能取到控件」决定返回短路径还是 SAFEZONE 长前缀。
        # Create() 阶段控件树还没挂载（实机日志：OnHandlePushScreen 在本函数之后才出现），
        # 于是 GetBaseUIControl 一律返回 None，_path() 把 SAFEZONE 长前缀交给
        # AddTouchEventHandler / 动画绑定 —— 按钮被绑到一条根本不存在的路径上，
        # 挂载完成后也不会自动纠正，这就是「点按钮没反应」的直接原因。
        # 现在：绑定与动画一律用画布内的规范短路径；取控件交给 _ctrl() 兼容两种前缀。
        return PATHS[key]

    def _edit(self, key):
        try:
            c = self._ctrl(PATHS[key])
            return c.asTextEditBox() if c else None
        except Exception:
            return None

    def _label(self, key):
        try:
            c = self._ctrl(PATHS[key])
            return c.asLabel() if c else None
        except Exception:
            return None

    def _button(self, key):
        try:
            c = self._ctrl(PATHS[key])
            return c.asButton() if c else None
        except Exception:
            return None

    def _readInt(self, key, default=0, allowEmpty=False):
        e = self._edit(key)
        if not e:
            return default
        try:
            s = (e.GetEditText() or '').strip()
        except Exception:
            return default
        if not s:
            return (None if allowEmpty else default)
        try:
            return int(s)
        except Exception:
            return default

    def _readStr(self, key, default=u''):
        e = self._edit(key)
        if not e:
            return default
        try:
            return (e.GetEditText() or '').strip() or default
        except Exception:
            return default

    def _setText(self, key, text):
        """给控件写文字。
        V16.4 起对 button 调 asLabel() 会原生崩，所以按钮一律写它的 btn_label；
        V16.6 改成按 BUTTON_KEYS 直接选路，不再逐个路径试探（那会产生大量引擎告警）。"""
        p = PATHS.get(key)
        if not p:
            return
        cand = p + '/btn_label' if key in BUTTON_KEYS else p
        c = self._ctrl(cand)
        if not c:
            return
        try:
            l = c.asLabel()
        except Exception:
            return
        if not l:
            return
        try:
            l.SetText(text)
        except Exception as e:
            print('[OneKeyV16.12] SET TEXT FAILED key=%s path=%s err=%s' % (key, cand, e))

    def _setEdit(self, key, val):
        e = self._edit(key)
        if e:
            try:
                e.SetEditText(str(val))
            except Exception:
                pass

    def _system(self):
        return clientApi.GetSystem(MOD_NAMESPACE, CLIENT_SYSTEM)

    def _bind(self, key, func):
        path = self._path(key)
        try:
            self.AddTouchEventHandler(path, func, {'isSwallow': True})
        except Exception as e:
            # 修 V11 bug：原先 except: pass 把绑定失败全吞了
            print('[OneKeyV16.12] BIND FAILED key=%s path=%s err=%s' % (key, path, e))

    def _dumpPaths(self, tag, rootPath=None):
        """打印真实控件路径。
        V16.2 修：GetAllChildrenPath 的参数是「从 main 节点开始的父控件路径」，
        传 '' 或 '/' 不是合法控件路径，会稳定返回空 list —— V16/V16.1 的
        PATHS[BROWSER] count=0 有一半是这个原因（另一半是没挂载）。"""
        root = rootPath or self._ROOT
        got = []
        for r in (root, '/', ''):
            try:
                got = self.GetAllChildrenPath(r) or []
            except Exception as e:
                print('[OneKeyV16.12] GetAllChildrenPath(%r) failed: %s' % (r, e))
            if got:
                break
        print('[OneKeyV16.12] PATHS[%s] count=%d root=%s %s'
              % (tag, len(got), root, got[:80]))
        return got

    # ---- 画布挂载门控 ----
    # PushScreen 只是把界面压栈，控件树在 OnHandlePushScreen 之后才挂上；
    # 实机会话 session-3bfc852f 里 Create() 的每一次 GetBaseUIControl 都在挂载之前。
    # V16.1 只查 GetBaseUIControl(根) 是否非空 —— 容器先挂上、子控件后挂，
    # 于是「假 mounted」（实机 session-bc1df4b3：打印 mounted try=0 却 count=0）。
    # V16.2 改成和 _dumpPaths 同口径：根控件下真的能枚举到子控件才算就绪。
    _ROOT = '/'

    def _rootChildren(self):
        try:
            return self.GetAllChildrenPath(self._ROOT) or []
        except Exception:
            return []

    # 兜底探针：万一 GetAllChildrenPath 在当前引擎对自绘屏不返回子节点，
    # 只要根下这几个已知子控件取得到，也说明画布已挂载（静态控件齐了）。
    _PROBES = ()

    def _rootReady(self):
        if len(self._rootChildren()) > 0:
            return True
        for p in self._PROBES:
            try:
                if self.GetBaseUIControl(p) is not None:
                    return True
            except Exception:
                pass
        return False

    def _isUp(self, args):
        try:
            return args.get('TouchEvent') == clientApi.GetMinecraftEnum().TouchEvent.TouchUp
        except Exception:
            # V16.2 修：V16/V16.1 这里 return True —— 参数一异常就当「抬起」，
            # 结果按一下就关、没抬手就关。宁可漏触也不误触，兜底改成 False。
            return False

    # ---- 双击确认（沿用 V8） ----
    def _setCd(self, key, text):
        l = self._label(key)
        if not l:
            return
        if text:
            try:
                l.SetAlpha(1.0)
                l.SetText(text)
            except Exception:
                pass
        else:
            self._setText(key, u'')

    def _clearAllCds(self, instant=False):
        for k in CONFIRM_KEYS:
            key = 'cd_' + k
            if key not in PATHS:
                continue
            if instant:
                # Create 初始化：直接清，不播淡出动画
                self._setText(key, u'')
                try:
                    self._label(key).SetAlpha(1.0)
                except Exception:
                    pass
            else:
                self._setCd(key, u'')

    def _arm(self, key):
        if key not in CONFIRM_KEYS:
            return True
        now = time.time()
        if getattr(self, 'pending', None) == key and (now - getattr(self, 'pendingAt', 0)) <= CONFIRM_WINDOW:
            self.pending = None
            self._clearAllCds()
            return True
        self._clearAllCds()
        self.pending = key
        self.pendingAt = now
        self._setCd('cd_' + key, u'%ds' % int(math.ceil(CONFIRM_WINDOW)))
        self.SetStatus(u'请在 %d 秒内再点一次「%s」确认'
                       % (int(CONFIRM_WINDOW), CONFIRM_LABELS.get(key, key)))
        return False

    def Update(self):
        # 【第三条·核心】官方逐帧钩子，参数无、1秒30帧。
        # 一处覆盖四屏：BrowserScreen.Update 会调 _BaseScreen.Update(self)，
        # 其余三屏直接继承本方法。
        self._animTicks = getattr(self, '_animTicks', 0) + 1
        if self._animTicks == 1 or self._animTicks % 30 == 0:
            print('[OneKeyV16.12] UPDATE ui=%s frame=%d'
                  % (self.__class__.__name__, self._animTicks))
        if not getattr(self, 'pending', None):
            return
        left = CONFIRM_WINDOW - (time.time() - self.pendingAt)
        if left <= 0:
            self._setCd('cd_' + self.pending, u'')
            self.pending = None
            self.SetStatus(u'确认超时，已取消；再次点击将重新计时')
        else:
            self._setCd('cd_' + self.pending, u'%ds' % int(math.ceil(left)))

    def SetStatus(self, text):
        """V16.2：状态提示改走原版 SetTipMessage（物品栏上方的指令式提示），
        不再画在面板里。接口：GameComponentClient.SetTipMessage(message)，见本地
        `世界/消息.md`（:335 定义 / :393 客户端示例）。
        万一该接口在当前引擎版本不可用，退回面板标签，别让状态彻底看不见。"""
        if self._tip(text):
            return
        key = getattr(self, 'STATUS_KEY', None)
        if key:
            self._setText(key, text)

    def _tip(self, text):
        if not text:
            return False
        try:
            comp = clientApi.GetEngineCompFactory().CreateGame(clientApi.GetLevelId())
            return bool(comp.SetTipMessage(text))
        except Exception as e:
            print('[OneKeyV16.12] TIP FAILED %s' % e)
            return False

    def SetStackInfo(self, depth, top, redo=0, redoTop=u'无'):
        key = getattr(self, 'STACK_KEY', None)
        if key:
            self._setText(key, u'可撤回 %d 次（%s） ｜ 可恢复 %d 次（%s）'
                          % (int(depth), top, int(redo), redoTop))

    def SetDim(self, priorityDim, currentDim):
        """四个界面都可能收到维度变化，各自决定要不要显示。"""
        pass


# =====================================================================
# ① 可拖动 HUD：悬浮右侧边缘，三个按钮
# =====================================================================
class HudScreen(_BaseScreen):

    STATUS_KEY = 'hud_status'
    _ROOT = '/hud_panel'
    _PROBES = ('/hud_panel/hud_drag', '/hud_panel/hud_open')

    # ---- V16.4：HUD 自适应尺寸 ----
    # MC 的 UI 适配区按 320x210 设计（本地 `20-界面适配预览和方法.md`），
    # 画布再按整数倍放大。V16 的 102x148 在 240 高的画布上占 62%，手机根本放不下。
    # 这里把设计尺寸压到 84x92，并按「画布实际大小」再等比缩一次（下限 0.7，
    # 保证字不至于太小）。
    HUD_DESIGN = (72.0, 80.0)
    HUD_LAYOUT = {
        # key: (宽, 高, 中心偏移x, 中心偏移y)
        'hud_drag':     (48, 12, 0, -30),
        'hud_open':     (48, 12, 0, -15),
        'hud_undo':     (48, 12, 0, 0),
        'cd_hud_undo':  (14, 9, 29, 0),
        'hud_redo':     (48, 12, 0, 15),
        'cd_hud_redo':  (14, 9, 29, 15),
        'hud_close':    (56, 12, 0, 30),
        'hud_restore':  (18, 12, 0, 0),
    }
    # V16.12：hud_status 从这里删掉。原来它在列表里，展开时会被 SetVisible(True)
    # 重新显示出来 —— 用户要的是「HUD 上不要有自绘文字，全部走原版提示」。
    HUD_BODY_KEYS = ('hud_drag', 'hud_open', 'hud_undo', 'hud_redo',
                     'cd_hud_undo', 'cd_hud_redo', 'hud_close')

    def __init__(self, namespace, name, param):
        ScreenNode.__init__(self, namespace, name, param)
        self.pending = None
        self.pendingAt = 0.0
        self.dragging = False
        self.dragStart = None
        self.dragOrigin = None
        self._k = 1.0
        self._cw = 320.0
        self._ch = 210.0

    # ---------------- 尺寸 / 定位 ----------------
    def _canvasSize(self):
        """画布在「适配单位」下的大小。
        依据 `20-界面适配预览和方法.md`：固定像素会乘以整数倍 a，
        a = min(floor(画布宽/320), floor(画布高/210))，所以设计单位 = 像素 / a。"""
        try:
            comp = clientApi.GetEngineCompFactory().CreateGame(clientApi.GetLevelId())
            w, h = comp.GetScreenSize()
            w, h = float(w), float(h)
            if w < 100 or h < 100:
                raise ValueError('bad screen size %sx%s' % (w, h))
            a = max(1, min(int(w // 320), int(h // 210)))
            return w / a, h / a
        except Exception as e:
            print('[OneKeyV16.12] SCREEN SIZE FAILED %s' % e)
            return 320.0, 210.0

    def _fitScale(self):
        cw, ch = self._canvasSize()
        self._cw, self._ch = cw, ch
        k = min(1.0, (cw * 0.92) / self.HUD_DESIGN[0],
                (ch * 0.38) / self.HUD_DESIGN[1])
        self._k = max(0.7, min(1.0, k))
        print('[OneKeyV16.12] HUD canvas=%.0fx%.0f k=%.2f' % (cw, ch, self._k))

    def _panelSize(self, collapsed=False):
        if collapsed:
            w, h = self.HUD_LAYOUT['hud_restore'][0], self.HUD_LAYOUT['hud_restore'][1]
        else:
            w, h = self.HUD_DESIGN
        return w * self._k, h * self._k

    def _setPanelPos(self, x, y):
        c = self._ctrl(PATHS['hud_panel'])
        if not c:
            return
        pw, ph = self._panelSize(getattr(self, '_collapsed', False))
        x = max(0.0, min(float(x), max(0.0, self._cw - pw)))
        y = max(0.0, min(float(y), max(0.0, self._ch - ph)))
        try:
            c.SetAnchorFrom('top_left')
            c.SetAnchorTo('top_left')
            c.SetPosition((x, y))
        except Exception as e:
            print('[OneKeyV16.12] SET POS FAILED %s' % e)

    def _applyLayout(self):
        k = self._k
        p = self._ctrl(PATHS['hud_panel'])
        if p:
            w, h = self._panelSize(False)
            p.SetSize((w, h))
        for key, (w, h, x, y) in self.HUD_LAYOUT.items():
            c = self._ctrl(PATHS[key])
            if not c:
                continue
            try:
                c.SetSize((w * k, h * k))
                c.SetPosition((x * k, y * k))
                # btn_label 在 JSON 里是固定尺寸，不跟着缩会溢出按钮
                lab = self._ctrl(PATHS[key] + '/btn_label')
                if lab:
                    lab.SetSize((w * k, h * k))
            except Exception as e:
                print('[OneKeyV16.12] LAYOUT FAILED key=%s err=%s' % (key, e))
        st = self._ctrl(PATHS['hud_status'])
        if st:
            st.SetVisible(False)     # 状态改走原版 SetTipMessage，面板里不再占一行

    def Create(self):
        self._dumpPaths('HUD')
        self._fitScale()
        self._applyLayout()
        self._bind('hud_open', self.OnOpen)
        self._bind('hud_undo', self.OnUndo)
        self._bind('hud_redo', self.OnRedo)
        # 拖动只走 AddTouchEventHandler 一条链路（down/move/up 在里面分派）
        self._bind('hud_drag', self.OnDragTouch)
        self._bind('hud_close', self.OnHide)
        self._bind('hud_restore', self.OnRestore)
        self._clearAllCds(True)
        self._setCollapsed(False)
        # V16.12：位置按世界存档；第一次进存档放左侧、竖直居中
        self._loadPos()
        self.PlayOpen()
        self.SetStatus(u'拖我放到任意位置 ｜ 打开 / 撤回 / 恢复')

    # ---------------- V16.12：HUD 位置存档 ----------------
    def _loadPos(self):
        pw, ph = self._panelSize(False)
        pos = None
        try:
            comp = clientApi.GetEngineCompFactory().CreateConfigClient(clientApi.GetLevelId())
            d = comp.GetConfigData(HUD_POS_KEY, False)
            if isinstance(d, dict) and ('x' in d) and ('y' in d):
                pos = (float(d['x']), float(d['y']))
        except Exception as e:
            print('[OneKeyV16.12] HUD pos load failed %s' % e)
        if pos is None:
            pos = (4.0, (self._ch - ph) / 2.0)      # 左侧、竖直居中
            print('[OneKeyV16.12] HUD pos default left %s' % (pos,))
            self._setPanelPos(pos[0], pos[1])
            self._savePos()
            return
        print('[OneKeyV16.12] HUD pos restored %s' % (pos,))
        self._setPanelPos(pos[0], pos[1])

    def _savePos(self):
        c = self._ctrl(PATHS['hud_panel'])
        if not c:
            return
        try:
            pos = c.GetPosition()
            comp = clientApi.GetEngineCompFactory().CreateConfigClient(clientApi.GetLevelId())
            comp.SetConfigData(HUD_POS_KEY, {'x': float(pos[0]), 'y': float(pos[1])}, False)
            print('[OneKeyV16.12] HUD pos saved %s' % (pos,))
        except Exception as e:
            print('[OneKeyV16.12] HUD pos save failed %s' % e)

    def _setCollapsed(self, collapsed):
        self._collapsed = bool(collapsed)
        for key in self.HUD_BODY_KEYS:
            c = self._ctrl(PATHS[key])
            if c:
                c.SetVisible(not collapsed)
        r = self._ctrl(PATHS['hud_restore'])
        if r:
            r.SetVisible(collapsed)
        p = self._ctrl(PATHS['hud_panel'])
        if p:
            w, h = self._panelSize(collapsed)
            p.SetSize((w, h))
        # 收起/展开后重新夹一次，避免缩小时跑到屏幕外
        if p:
            try:
                pos = p.GetPosition()
                self._setPanelPos(pos[0], pos[1])
            except Exception:
                pass
        print('[OneKeyV16.12] HUD collapsed=%s panel=%s restore=%s'
              % (collapsed, bool(p), bool(r)))

    def OnHide(self, args):
        if not self._isUp(args):
            return
        try:
            self._setCollapsed(True)
        except Exception as e:
            print('[OneKeyV16.12] HIDE FAILED %s' % e)

    def OnRestore(self, args):
        if not self._isUp(args):
            return
        try:
            self._setCollapsed(False)
        except Exception as e:
            print('[OneKeyV16.12] RESTORE FAILED %s' % e)

    def PlayOpen(self):
        # HUD 不做入场动画：它带拖动（SetPosition），按文档挂了 offset 动画后
        # 运行期就不能再用 SetPosition，得不偿失。静态出现即可。
        pass

    # ---------------- 拖动：拖到哪停到哪，不许出屏 ----------------
    def OnDragTouch(self, args):
        te = args.get('TouchEvent')
        E = clientApi.GetMinecraftEnum().TouchEvent
        try:
            if te == E.TouchDown:
                self._dragBegin(args)
            elif te == E.TouchMove:
                self._dragMove(args)
            elif te == E.TouchUp or te == E.TouchCancel:
                self._dragEnd()
        except Exception as e:
            print('[OneKeyV16.12] DRAG FAILED evt=%s err=%s' % (te, e))
        seen = getattr(self, '_dragSeen', None)
        if seen is None:
            seen = {}
            self._dragSeen = seen
        if te not in seen:
            seen[te] = True
            print('[OneKeyV16.12] DRAG evt=%s' % (te,))

    def _dragBegin(self, args):
        self.dragging = True
        self.dragStart = (float(args.get('TouchPosX', 0)), float(args.get('TouchPosY', 0)))
        c = self._ctrl(PATHS['hud_panel'])
        self.dragOrigin = c.GetPosition() if c else (0, 0)
        print('[OneKeyV16.12] DRAG down at %s origin=%s'
              % (self.dragStart, self.dragOrigin))

    def _dragMove(self, args):
        if not self.dragging or not self.dragStart:
            return
        dx = float(args.get('TouchPosX', 0)) - self.dragStart[0]
        dy = float(args.get('TouchPosY', 0)) - self.dragStart[1]
        self._setPanelPos(self.dragOrigin[0] + dx, self.dragOrigin[1] + dy)

    def _dragEnd(self):
        if not self.dragging:
            return
        self.dragging = False
        c = self._ctrl(PATHS['hud_panel'])
        if not c:
            return
        pos = c.GetPosition()
        pw, ph = self._panelSize(getattr(self, '_collapsed', False))
        tx = max(0.0, min(float(pos[0]), max(0.0, self._cw - pw)))
        ty = max(0.0, min(float(pos[1]), max(0.0, self._ch - ph)))
        if abs(tx - pos[0]) > 0.5 or abs(ty - pos[1]) > 0.5:
            # 越界直接夹回临界值（不再用手写回弹动画）
            self._setPanelPos(tx, ty)
            print('[OneKeyV16.12] DRAG clamp %s -> (%s, %s)' % (pos, tx, ty))
        print('[OneKeyV16.12] DRAG up at %s' % (pos,))
        self._savePos()
        # 位置只用原版提示播报，HUD 面板上不再显示文字
        self.SetStatus(u'HUD 已移动到 (%d, %d)' % (tx, ty))

    def SetDim(self, priorityDim, currentDim):
        self.SetStatus(u'当前维度：%s' % DIM_NAMES.get(currentDim, u'维度%s' % currentDim))

    def OnOpen(self, args):
        if self._isUp(args):
            sys = self._system()
            if sys:
                sys.OpenBrowser()
                sys.RequestFlat()
                sys.QueryStack()

    def OnUndo(self, args):
        if not self._isUp(args) or not self._arm('hud_undo'):
            return
        sys = self._system()
        if sys:
            self.SetStatus(u'撤回请求已发送…')
            sys.Undo(1)

    def OnRedo(self, args):
        if not self._isUp(args) or not self._arm('hud_redo'):
            return
        sys = self._system()
        if sys:
            self.SetStatus(u'正在恢复刚才撤掉的…')
            sys.Redo(1)


# =====================================================================
# ② 群系选择器：可滑动列表 + 点击详情 + 长按二级菜单
# =====================================================================
class BrowserScreen(_BaseScreen):
    _PANEL_KEY = 'browser_panel'
    _ROOT = '/panel'
    _PROBES = ('/panel/browser_close', '/panel/scroll', '/panel/dim_dropdown')

    STATUS_KEY = 'browser_status'
    STACK_KEY = 'browser_stack'
    ROW_H = 13      # V16.7：改回单栏 320x212，列表 300x104
    ROW_W = 292
    CONTENT_GRACE = 60      # 根挂载后等 scroll 内容生成的上限（帧，约 2s）

    def __init__(self, namespace, name, param):
        ScreenNode.__init__(self, namespace, name, param)
        self.pending = None
        self.pendingAt = 0.0
        self.rows = []          # [(childName, bid)]
        self.isFlat = False
        self.keyword = u''
        self.touchDownAt = {}
        self._lastSearchCheck = 0.0
        self.priorityDim = DIM_OVERWORLD
        self.currentDim = DIM_OVERWORLD
        self.dropdownOpen = False
        self._ready = False     # 列表容器就绪（可建行）
        self._bound = False     # 绑定/入场动画已做过一次（绝不允许重做）
        self._tries = 0

    _ANIM_NS = 'onekeybiome_v16_browser'

    def PlayOpen(self):
        # 官方属性动画（JSON 顶层 anim_*）：黑幕 alpha 0→0.5、面板下滑、面板缩放、标题渐显
        self._playAnim(self._ctrl('/mask'), 'alpha', 'anim_mask_in')
        p = self._ctrl('/panel')
        self._playAnim(p, 'offset', 'anim_panel_in')
        self._playAnim(p, 'size', 'anim_panel_size')
        self._playAnim(self._ctrl('/panel/detail_title'), 'alpha', 'anim_title_in')

    def Create(self):
        # V16.1 修 BUG-1：Create() 阶段控件树还没挂载，V16 在这里
        # _dumpPaths（count=0）、_bind（绑到 SAFEZONE 错路径）、Rebuild（塞空气）、
        # PlayOpen（mask 取不到 → MASK IN FAILED）全都空转。
        # 现在只置标志，真正的一次性初始化推到 _ensureReady()。
        self._ready = False
        self._bound = False
        self._tries = 0

    def _ensureReady(self):
        """挂载后的首次初始化：绑定 / 建行 / 入场动画。
        分两级：_bound（绑定+入场动画，只做一次）和 _ready（列表容器就绪）。
        Rebuild 失败只把 _ready 打回 False 重等容器，绝不能让 _bound 重来 ——
        否则 AddTouchEventHandler 会被绑两遍，点一下触发两次。"""
        if self._ready:
            return True
        self._tries += 1
        rootOk = self._rootReady()
        if not rootOk:
            if self._tries in (1, 10, 30, 60, 180):
                print('[OneKeyV16.12] BROWSER waiting try=%d root=%s'
                      % (self._tries, bool(rootOk)))
            if self._tries == 180:
                print('[OneKeyV16.12] BROWSER MOUNT FAILED 6s 取不到 %s' % self._ROOT)
            return False
        if not self._bound:
            self._bound = True
            print('[OneKeyV16.12] BROWSER mounted try=%d -> bind/animate' % self._tries)
            self._dumpPaths('BROWSER', '/panel')
            self._bind('browser_close', self.OnClose)
            self._bind('detail_tp', self.OnTp)
            self._bind('dim_dropdown', self.OnDropdown)
            self._bind('dim_goto', self.OnGoto)
            for d in DIM_ORDER:
                self._bind('dim_opt_%d' % d, self._makePickDim(d))
            self._setDropdownVisible(False, False)
            sys = self._system()
            if sys:
                # 打开瞬间优先展示玩家所在维度（V16 在 OpenBrowser 里调 SetDim，
                # 那时控件也没挂载，文案全丢；这里补上）
                self.SetDim(sys.priorityDim, sys.currentDim)
                sys.QueryStack()
                sys.RequestFlat()
            self._setText('detail_title', u'点一行看详情 ｜ 长按弹菜单')
            self.PlayOpen()
        # 二级：scroll 内容控件（引擎生成得比静态控件晚）
        content = self._contentControl()
        if content is None and self._tries < self.CONTENT_GRACE:
            if self._tries in (1, 10, 30, 60):
                print('[OneKeyV16.12] BROWSER waiting content try=%d' % self._tries)
            return False
        if content is None:
            print('[OneKeyV16.12] BROWSER content 超时未生成，按路径兜底')
        self._ready = True
        self.Rebuild()
        return True

    def _contentControl(self):
        """scroll_view 的内容控件（官方接口，不猜路径）。
        browser.json 里 scroll 是 scroll_view + $touch:true，
        $scrolling_content = onekeybiome_v16_browser.biome_list_content。"""
        sv = self._ctrl(PATHS['browser_scroll'])
        if not sv:
            return None
        try:
            return sv.asScrollView().GetScrollViewContentControl()
        except Exception as e:
            if not getattr(self, '_scrollErr', False):
                self._scrollErr = True
                print('[OneKeyV16.12] SCROLL GetContentControl FAILED %s' % e)
            return None

    # ---- 下拉菜单：可折叠 / 可再展示 ----
    def _setMenuVisibleNow(self, show):
        """仓库：SetVisible 是 BaseUIControl 的方法（不是 ScreenNode 的）。"""
        for key in ('dim_menu', 'dim_opt_0', 'dim_opt_1', 'dim_opt_2'):
            try:
                c = self.GetBaseUIControl(self._path(key))
                if c:
                    c.SetVisible(bool(show))
            except Exception:
                pass
        try:
            self.UpdateScreen()
        except Exception:
            pass

    def _setDropdownVisible(self, show, animate=True):
        """V16.12（测试版）：下拉菜单改为直接显隐（原来的手写缩放动画去掉了）。"""
        self.dropdownOpen = bool(show)
        self._setMenuVisibleNow(bool(show))
        arrow = u'▲' if show else u'▼'
        try:
            lab = self.GetBaseUIControl(self._path('dim_dropdown') + '/btn_label')
            if lab and hasattr(lab, 'asLabel'):
                lab.asLabel().SetText(u'%s  %s' % (DIM_NAMES.get(self.priorityDim, u'主世界'), arrow))
        except Exception:
            pass

    def OnDropdown(self, args):
        if self._isUp(args):
            self._setDropdownVisible(not self.dropdownOpen)

    def _makePickDim(self, dim):
        def cb(args):
            if not self._isUp(args):
                return
            sys = self._system()
            if sys:
                sys.SetPriorityDim(dim)
            self._setDropdownVisible(False)     # 选完自动折叠
        return cb

    def OnGoto(self, args):
        if self._isUp(args):
            sys = self._system()
            if sys:
                sys.SwitchDim(self.priorityDim)
                self._setDropdownVisible(False)

    def SetDim(self, priorityDim, currentDim):
        self.priorityDim = int(priorityDim)
        self.currentDim = int(currentDim)
        self._setDropdownVisible(False)
        self._setText('dim_hint',
                      u'优先展示 %s ｜ 玩家当前在 %s'
                      % (DIM_NAMES.get(self.priorityDim, u'?'),
                         DIM_NAMES.get(self.currentDim, u'?')))

    def Update(self):
        _BaseScreen.Update(self)
        if not self._ensureReady():
            return
        now = time.time()
        if now - self._lastSearchCheck < 0.4:
            return
        self._lastSearchCheck = now
        kw = self._readStr('browser_search', u'')
        if kw != self.keyword:
            self.Rebuild(kw)

    def _clearRows(self):
        """移除上次克隆出来的行，保留模板。"""
        if not getattr(self, '_contentPath', None):
            return
        content = self._ctrl(self._contentPath)
        if not content:
            return
        for childName, bid in self.rows:
            try:
                child = self.GetBaseUIControl(self._contentPath + '/' + childName)
                if child:
                    self.RemoveChildControl(child)
            except Exception:
                pass
        self.rows = []

    def _resolveContent(self):
        """返回 (内容控件, 内容路径)。全程用官方控件接口，不猜路径。
        V16.1 用 GetScrollViewContentPath() 拿字符串，实机 6 次全是
        「SCROLL content path 控件不存在」——路径拿到了也解析不到控件。
        V16.2 改用 GetScrollViewContentControl() 直接拿控件实例，
        路径由控件自己的 GetPath() 反推（Clone 需要字符串路径）。"""
        c = self._contentControl()
        if c:
            try:
                return c, c.GetPath()
            except Exception as e:
                print('[OneKeyV16.12] SCROLL GetPath FAILED %s' % e)
        # 兜底：写死的触屏路径（$touch:true 时理论上是这条）
        c2 = self._ctrl(PATHS['browser_content'])
        if c2:
            print('[OneKeyV16.12] SCROLL 退回写死路径 %s' % PATHS['browser_content'])
            return c2, PATHS['browser_content']
        return None, None

    def Rebuild(self, keyword=None):
        """用 Clone 把模板行复制成目录里的每一条，挂到 scroll_view content 下。"""
        if not getattr(self, '_ready', False):
            # 还没挂载，建行必然塞空气；_ensureReady() 挂载后会自己调一次。
            return
        sys = self._system()
        if not sys or not sys.catalog:
            return
        if keyword is not None:
            self.keyword = keyword
        self._clearRows()
        items = sys.catalog.Items(self.keyword, self.priorityDim)
        content, contentPath = self._resolveContent()
        if not content or not contentPath:
            # 不许静默往 None 里塞行——拿不到容器就明确报错（自检第 1 条）
            print('[OneKeyV16.12] REBUILD FAILED content 取不到 items=%d' % len(items))
            self.SetStatus(u'滑动容器没找到，请把这条日志发给接手人')
            # 别把面板判死刑：容器可能是晚一步才生成的，放回门控下一轮再等
            self._ready = False
            self._tries = 0
            return
        self._contentPath = contentPath
        # 模板行就在内容里（$scrolling_content = biome_list_content）
        tpl = None
        try:
            tpl = content.GetChildByName('row_template')
        except Exception as e:
            print('[OneKeyV16.12] SCROLL GetChildByName FAILED %s' % e)
        if tpl:
            try:
                tplPath = tpl.GetPath()
            except Exception:
                tplPath = contentPath + '/row_template'
        else:
            tplPath = contentPath + '/row_template'
            if not self._ctrl(tplPath):
                if self._ctrl(PATHS['row_template']):
                    tplPath = PATHS['row_template']
                else:
                    print('[OneKeyV16.12] REBUILD FAILED row_template 取不到 content=%s'
                          % contentPath)
                    return
        tpl = self._ctrl(tplPath)
        if tpl:
            # 模板行本身也是内容里的一个按钮，不藏起来会跟第一行重叠；
            # 但必须先亮着克隆（克隆体会继承 visible），克隆完再藏。
            try:
                tpl.SetVisible(True)
            except Exception:
                pass

        for i, b in enumerate(items):
            bid = b['id']
            childName = 'row_%d' % i
            ok = False
            try:
                ok = bool(self.Clone(tplPath, contentPath, childName, False, False))
            except Exception as e:
                print('[OneKeyV16.12] CLONE FAILED row=%d err=%s' % (i, e))
            if not ok:
                try:
                    self.CreateChildControl('onekeybiome_v16_browser.row_template',
                                            childName, content, False)
                except Exception as e:
                    print('[OneKeyV16.12] CREATE ROW FAILED row=%d err=%s' % (i, e))
                    break
            rowPath = contentPath + '/' + childName
            row = self.GetBaseUIControl(rowPath)
            if not row:
                continue
            try:
                # V16.2：行按 top_left 锚点从内容顶部往下排。
                # 模板行 JSON 里是 center/center，不改锚点的话 89 行会全部叠在中间。
                row.SetAnchorFrom('top_left')
                row.SetAnchorTo('top_left')
                row.SetPosition((0, i * self.ROW_H))
                # V16.4：按钮铺满整行，label 也铺满 —— 看到的框就是能点的框
                row.SetSize((self.ROW_W, self.ROW_H))
                lab0 = self.GetBaseUIControl(rowPath + '/btn_label')
                if lab0:
                    lab0.SetSize((self.ROW_W - 6, self.ROW_H - 4))
            except Exception as e:
                if i == 0:
                    print('[OneKeyV16.12] ROW LAYOUT FAILED %s' % e)
            # 改文字：按钮内的 btn_label
            try:
                lab = self.GetBaseUIControl(rowPath + '/btn_label')
                if lab and hasattr(lab, 'asLabel'):
                    # V16.9：行里只放中文名。原来「中文 · minecraft:xxx」在 292 宽的行里
                    # 直接溢出到框外（截图实测），命名空间放下面的详情行就够了。
                    lab.asLabel().SetText(u'%s' % sys.catalog.Label(bid))
            except Exception:
                pass
            # 短按 / 长按
            try:
                btn = row.asButton()
                if btn:
                    btn.AddTouchEventParams({'isSwallow': False})  # 不吞，留给 scroll_view 滑动
                    btn.SetButtonTouchDownCallback(self._makeDown(bid))
                    btn.SetButtonTouchUpCallback(self._makeUp(bid))
                    btn.SetButtonTouchCancelCallback(self._makeCancel(bid))
            except Exception:
                pass
            self.rows.append((childName, bid))
        if tpl:
            try:
                tpl.SetVisible(False)
            except Exception:
                pass
        try:
            self.UpdateScreen()
        except Exception:
            pass
        # 文档：可拖动范围 = scrolling_content.size - scrolling_view_port.size，
        # 内容动态变化必须手动 SetSize，否则引擎算不出可滚范围。
        try:
            if content:
                content.SetSize((self.ROW_W, max(self.ROW_H, len(items) * self.ROW_H)))
            self.UpdateScreen()
        except Exception as e:
            print('[OneKeyV16.12] SCROLL SIZE FAILED %s' % e)
        # 建行/搜索是高频动作，这条只写面板标签，不弹 tip（否则每敲一个字弹一条）
        self._setText('browser_status',
                      u'%s 优先 ｜ 共 %d 个群系 ｜ 上下滑动查看更多'
                      % (DIM_NAMES.get(self.priorityDim, u'?'), len(items)))
        print('[OneKeyV16.12] REBUILD OK rows=%d content=%s'
              % (len(self.rows), contentPath))

    ROW_SLOP = 12.0      # 手指移动超过这个距离（适配单位）就算「滑动」，不算点击

    def _makeDown(self, bid):
        def cb(args):
            self.touchDownAt[bid] = (time.time(),
                                     float(args.get('TouchPosX', 0)),
                                     float(args.get('TouchPosY', 0)))
        return cb

    def _makeCancel(self, bid):
        def cb(args):
            self.touchDownAt.pop(bid, None)
        return cb

    def _makeUp(self, bid):
        def cb(args):
            rec = self.touchDownAt.pop(bid, None)
            sys = self._system()
            if not sys or not rec:
                return
            t0, x0, y0 = rec
            dur = time.time() - t0
            dx = float(args.get('TouchPosX', 0)) - x0
            dy = float(args.get('TouchPosY', 0)) - y0
            dist = math.sqrt(dx * dx + dy * dy)
            if dist > self.ROW_SLOP:
                # V16.4：手指在列表上滑动 → 只滚列表，不点行。
                # 实机反馈：一滑就误触，直接弹到「生成 / 置顶」页。
                print('[OneKeyV16.12] ROW swipe ignore dist=%.1f dur=%.2f' % (dist, dur))
                return
            if dur >= LONG_PRESS_SEC:
                print('[OneKeyV16.12] ROW longpress %s dur=%.2f' % (bid, dur))
                sys.OpenLongPress(bid)       # 长按 → 二级菜单
            else:
                print('[OneKeyV16.12] ROW tap %s dur=%.2f dist=%.1f' % (bid, dur, dist))
                # V16.6：先立刻把标题/命名空间写出来，别等定位回执 —— 点了要马上有反应
                try:
                    self._setText('detail_title',
                                  sys.catalog.Label(bid) if sys.catalog else bid)
                    self._setText('detail_ns', u'命名空间：%s' % bid)
                    self._setText('detail_locate', u'正在查找最近坐标…')
                    self.SetStatus(u'已选中 %s' % bid)
                except Exception as e:
                    print('[OneKeyV16.12] TAP FEEDBACK FAILED %s' % e)
                sys.RequestLocate(bid)       # 点击 → 命名空间 + 最近坐标
        return cb

    # ---- 详情 ----
    def ShowDetail(self, bid, locate):
        sys = self._system()
        label = sys.catalog.Label(bid) if sys and sys.catalog else bid
        self._setText('detail_title', u'%s' % label)
        self._setText('detail_ns', u'命名空间：%s' % bid)
        b = sys.catalog.Find(bid) if sys and sys.catalog else {}
        if b.get('enum') is not None:
            self._setText('detail_ns', u'命名空间：%s   （枚举 %s）' % (bid, b['enum']))
        self._setText('detail_rule', sys.RuleSummary(bid) if sys else u'')
        if not locate.get('ok'):
            self._setText('detail_locate', locate.get('msg') or u'没找到坐标')
            self._setText('detail_tp', u'（不可跳转）')
            return
        x, y, z = locate.get('x'), locate.get('y'), locate.get('z')
        self.lastCoord = (x, y, z)
        self._setText('detail_locate', u'最近坐标：%s, %s, %s' % (x, y, z))
        self._setText('detail_tp', u'点这里一键跳转 →')
        self.SetStatus(u'已找到 %s 的最近坐标' % bid)

    def SetFlat(self, flat):
        self.isFlat = bool(flat)
        if self.isFlat:
            self._setText('detail_locate', u'超平坦地图不生成自然群系')

    def OnTp(self, args):
        if not self._isUp(args):
            return
        c = getattr(self, 'lastCoord', None)
        sys = self._system()
        if c and sys:
            sys.RequestTp(c[0], c[1] or 80, c[2])

    def OnClose(self, args):
        if self._isUp(args):
            sys = self._system()
            if sys:
                sys.CloseBrowser()


# =====================================================================
# ③ 长按二级菜单：悬浮在主菜单前面，置顶 / 生成
# =====================================================================
class LongPressScreen(_BaseScreen):
    _PANEL_KEY = 'long_panel'
    _ROOT = '/menu'
    _PROBES = ('/menu/long_pin', '/menu/long_generate')

    def __init__(self, namespace, name, param):
        ScreenNode.__init__(self, namespace, name, param)
        self.pending = None
        self.pendingAt = 0.0
        self.bid = DEFAULT_BIOME
        self._ready = False
        self._tries = 0

    _ANIM_NS = 'onekeybiome_v16_longpress'

    def PlayOpen(self):
        self._playAnim(self._ctrl('/mask'), 'alpha', 'anim_mask_in')
        p = self._ctrl('/menu')
        self._playAnim(p, 'offset', 'anim_panel_in')
        self._playAnim(p, 'size', 'anim_panel_size')
        self._playAnim(self._ctrl('/menu/long_title'), 'alpha', 'anim_title_in')

    def Create(self):
        # V16.1：同 BrowserScreen，Create 阶段控件树未挂载，只置标志。
        self._ready = False
        self._tries = 0

    def _ensureReady(self):
        if self._ready:
            return True
        if not self._rootReady():
            self._tries += 1
            if self._tries in (1, 10, 60, 180):
                print('[OneKeyV16.12] LONGPRESS not mounted yet try=%d' % self._tries)
            if self._tries == 180:
                print('[OneKeyV16.12] LONGPRESS MOUNT FAILED 6s 仍取不到 %s' % self._ROOT)
            return False
        self._ready = True
        print('[OneKeyV16.12] LONGPRESS mounted try=%d' % self._tries)
        self._dumpPaths('LONGPRESS')
        self._bind('long_pin', self.OnPin)
        self._bind('long_generate', self.OnGenerate)
        self._bind('long_cancel', self.OnCancel)
        self._clearAllCds(True)
        # 长按目标群系由客户端系统的 pendingBiome 带进来（V16 在 PushScreen 后
        # 立刻 SetBiome，那时标题控件还没挂载，文字全丢）
        sys = self._system()
        if sys:
            self.SetBiome(sys.pendingBiome)
        self.PlayOpen()
        return True

    def Update(self):
        _BaseScreen.Update(self)
        self._ensureReady()

    def SetStatus(self, text):
        self._setText('long_title', text)

    def SetBiome(self, bid):
        self.bid = bid
        sys = self._system()
        label = sys.catalog.Label(bid) if sys and sys.catalog else bid
        self._setText('long_title', u'%s ｜ 置顶 / 生成' % label)
        pinTxt = u'取消置顶' if (sys and sys.catalog and sys.catalog.IsPinned(bid)) else u'置顶到最前'
        try:
            b = self._button('long_pin')
            lab = self.GetBaseUIControl(self._path('long_pin') + '/btn_label')
            if lab:
                lab.asLabel().SetText(pinTxt)
        except Exception:
            pass

    def OnPin(self, args):
        if not self._isUp(args):
            return
        sys = self._system()
        if sys:
            act = sys.TogglePin(self.bid)
            self.SetStatus(u'%s：%s' % (sys.catalog.Label(self.bid), act))
            sys.CloseLongPress()

    def OnGenerate(self, args):
        if not self._isUp(args) or not self._arm('long_generate'):
            return
        sys = self._system()
        if sys:
            sys.CloseLongPress()
            sys.OpenCoord(self.bid)

    def OnCancel(self, args):
        if self._isUp(args):
            sys = self._system()
            if sys:
                sys.CloseLongPress()


# =====================================================================
# ④ 矩形坐标面板（照用户画的表格）
# =====================================================================
class CoordScreen(_BaseScreen):
    _PANEL_KEY = 'coord_panel'
    _ROOT = '/box'
    _PROBES = ('/box/coord_generate', '/box/coord_switch')

    STATUS_KEY = 'coord_status'

    def __init__(self, namespace, name, param):
        ScreenNode.__init__(self, namespace, name, param)
        self.pending = None
        self.pendingAt = 0.0
        self.bid = DEFAULT_BIOME
        self.changeBiome = DEFAULT_CHANGE_BIOME
        self.dim = DIM_OVERWORLD
        # V16 P1：厚层/向上生成（默认不动，保持 V15 的 auto/down 行为）
        self.direction = 'down'
        self._ready = False
        self._tries = 0
        self.presetPos = None       # 玩家当前位置（只存，不自动写输入框）
        self._wantFill = False      # 只有玩家自己点「预设」才允许写输入框

    _ANIM_NS = 'onekeybiome_v16_coord'

    def PlayOpen(self):
        self._playAnim(self._ctrl('/mask'), 'alpha', 'anim_mask_in')
        p = self._ctrl('/box')
        self._playAnim(p, 'offset', 'anim_panel_in')
        self._playAnim(p, 'size', 'anim_panel_size')
        self._playAnim(self._ctrl('/box/coord_title'), 'alpha', 'anim_title_in')

    def Create(self):
        # V16.1：同 BrowserScreen，Create 阶段控件树未挂载，只置标志。
        self._ready = False
        self._tries = 0

    def _ensureReady(self):
        if self._ready:
            return True
        # V16.9：这一屏不用 GetAllChildrenPath 判就绪 —— 实机在 coord 挂载后整机卡死，
        # 时间点正好落在挂载后的第一帧。改成直接探一个已知子控件，代价更低、也不走树遍历。
        probe = self._ctrl('/box/coord_generate')
        if not probe:
            self._tries += 1
            if self._tries in (1, 10, 60, 180):
                print('[OneKeyV16.12] COORD not mounted yet try=%d' % self._tries)
            if self._tries == 180:
                print('[OneKeyV16.12] COORD MOUNT FAILED 6s 取不到 /box/coord_generate')
            return False
        self._ready = True
        print('[OneKeyV16.12] COORD mounted try=%d' % self._tries)
        # V16.4：分步日志。实机在 coord 面板挂载后直接闪退，没有 Python 报错，
        # 所以每一步都留一条，下一份日志的最后一条就是崩在哪。
        step = 'dump'
        try:
            # V16.9：这一屏跳过 GetAllChildrenPath（挂载后整机卡死的嫌疑点），只探控件
            print('[OneKeyV16.12] COORD dump probe=%s' % bool(self._ctrl('/box/coord_title')))
            step = 'bind'
            print('[OneKeyV16.12] COORD init %s' % step)
            self._bind('coord_preset', self.OnPreset)
            self._bind('coord_switch', self.OnSwitch)
            self._bind('coord_generate', self.OnGenerate)
            self._bind('coord_close', self.OnClose)
            self._bind('coord_dir', self.OnDir)
            step = 'clear-cd'
            print('[OneKeyV16.12] COORD init %s' % step)
            self._clearAllCds(True)
            step = 'biome'
            print('[OneKeyV16.12] COORD init %s' % step)
            sys = self._system()
            if sys:
                self.SetBiome(sys.pendingBiome)
                step = 'preset'
                print('[OneKeyV16.12] COORD init %s' % step)
                # V16.9：挂载这一帧不再 SetEditText（写输入框是卡死嫌疑之一）。
                # 先只取回玩家坐标存着；要填进输入框得等玩家自己点「预设」。
                self.presetPos = sys.coordPreset
                if not self.presetPos:
                    sys.RequestCurrentPos()
                if self.presetPos:
                    self.SetStatus(u'你当前位置：%s, %s, %s（点「预设」填入起点）'
                                  % tuple(self.presetPos))
            step = 'switch'
            print('[OneKeyV16.12] COORD init %s' % step)
            self._refreshSwitch()
            self._refreshDir()
            step = 'status'
            print('[OneKeyV16.12] COORD init %s' % step)
            self.SetStatus(u'起点默认玩家当前位置；终点自己填')
            step = 'animate'
            print('[OneKeyV16.12] COORD init %s' % step)
            self.PlayOpen()
            print('[OneKeyV16.12] COORD init done')
        except Exception as e:
            print('[OneKeyV16.12] COORD INIT FAILED at %s: %s' % (step, e))
        return True

    def Update(self):
        _BaseScreen.Update(self)
        self._ensureReady()

    def SetBiome(self, bid):
        self.bid = bid
        sys = self._system()
        label = sys.catalog.Label(bid) if sys and sys.catalog else bid
        self.dim = int(sys.priorityDim) if sys else DIM_OVERWORLD
        if self.dim == DIM_END:
            # 末地只有主岛，铺方块没有意义（原版限制也铺不出末地城）
            self.changeBiome = True
        self._setText('coord_title', u'%s ｜ 生成：%s'
                      % (DIM_NAMES.get(self.dim, u'?'), label))

    def SetDim(self, priorityDim, currentDim):
        self.dim = int(priorityDim)
        sys = self._system()
        label = sys.catalog.Label(self.bid) if sys and sys.catalog else self.bid
        self._setText('coord_title', u'%s ｜ 生成：%s'
                      % (DIM_NAMES.get(self.dim, u'?'), label))

    # ---- V16 P1：方向循环（向下 / 向上 / 双向） ----
    DIR_CYCLE = ('down', 'up', 'both')
    DIR_NAMES = {'down': u'向下', 'up': u'向上', 'both': u'双向'}

    def _refreshDir(self):
        self._setText('coord_dir', self.DIR_NAMES.get(self.direction, u'向下'))

    def OnDir(self, args):
        if self._isUp(args):
            i = self.DIR_CYCLE.index(self.direction) if self.direction in self.DIR_CYCLE else 0
            self.direction = self.DIR_CYCLE[(i + 1) % len(self.DIR_CYCLE)]
            self._refreshDir()
            self.SetStatus(u'方向：%s ｜ 厚度留空仍按规则自动' % self.DIR_NAMES[self.direction])

    # ---- ✅/❌ 开关 ----
    def _refreshSwitch(self):
        # V16.4：✅/❌ 换成文字。emoji 字形在部分引擎版本上会让文本布局炸掉，
        # 而实机正好是「一进 coord 面板就闪退」，先把这个变量排掉。
        mark = u'开' if self.changeBiome else u'关'
        self._setText('coord_switch', mark)
        self._setText('coord_switch_lbl',
                      u'将指定的区域改变为指定群系类型' if self.changeBiome
                      else u'只铺可见样式，不改群系类型')

    def OnSwitch(self, args):
        if not self._isUp(args):
            return
        if self.dim == DIM_END:
            self.SetStatus(u'末地只能改群系类型，不铺方块')
            return
        self.changeBiome = not self.changeBiome
        self._refreshSwitch()

    # ---- 起点预设 ----
    def ApplyPreset(self, pos):
        if not pos:
            return
        self.presetPos = pos
        if not self._wantFill:
            # 服务端回执到了，但玩家没点「预设」——只提示，不写输入框
            self.SetStatus(u'你当前位置：%s, %s, %s（点「预设」填入起点）' % tuple(pos))
            return
        self._wantFill = False
        print('[OneKeyV16.12] COORD fill sx/sy/sz = %s' % (tuple(pos),))
        self._setEdit('coord_sx', pos[0])
        self._setEdit('coord_sy', pos[1])
        self._setEdit('coord_sz', pos[2])
        print('[OneKeyV16.12] COORD fill done')
        self.SetStatus(u'已填入玩家当前位置 (%s, %s, %s)；终点自己写' % tuple(pos))

    def OnPreset(self, args):
        if not self._isUp(args):
            return
        self._wantFill = True       # 玩家明确要求填
        sys = self._system()
        if sys:
            if sys.coordPreset:
                self.ApplyPreset(sys.coordPreset)
            else:
                sys.RequestCurrentPos()

    # ---- 生成 ----
    def OnGenerate(self, args):
        if not self._isUp(args) or not self._arm('coord_generate'):
            return
        sys = self._system()
        if not sys:
            return
        sx, sy, sz = (self._readInt('coord_sx'), self._readInt('coord_sy'), self._readInt('coord_sz'))
        # V16.12：终点留空不再直接拦。留空 = 以起点为基准自动取 32×32×9 的一块，
        # 这样「点预设 → 点生成」两步就能出东西，不用手打 6 个数字。
        ex = self._readInt('coord_ex', None, allowEmpty=True)
        ey = self._readInt('coord_ey', None, allowEmpty=True)
        ez = self._readInt('coord_ez', None, allowEmpty=True)
        autoEnd = (ex is None) or (ey is None) or (ez is None)
        if ex is None:
            ex = sx + 32
        if ey is None:
            ey = sy + 9
        if ez is None:
            ez = sz + 32
        if autoEnd:
            print('[OneKeyV16.12] COORD end auto: (%d,%d,%d) -> (%d,%d,%d)'
                  % (sx, sy, sz, ex, ey, ez))
        # V16.10：全 0 基本就是「输入框没读到」——直接拦下并说清楚，别提交一个 0×0×0 的矩形
        if sx == 0 and sy == 0 and sz == 0 and ex == 0 and ey == 0 and ez == 0:
            print('[OneKeyV16.12] COORD submit blocked: all zero')
            self.SetStatus(u'六个坐标都是 0：请填坐标，或点「预设」取你当前位置')
            return
        # 自动把起终点规整成小→大，省得玩家纠结谁大谁小
        x0, x1 = min(sx, ex), max(sx, ex)
        y0, y1 = min(sy, ey), max(sy, ey)
        z0, z1 = min(sz, ez), max(sz, ez)
        # V16.5：末地只改群系类型、不铺方块
        noBlocks = (self.dim == DIM_END)
        if noBlocks:
            self.changeBiome = True
        params = {
            'biome': self.bid,
            'scope': 'rect',
            'x0': x0, 'y0': y0, 'z0': z0,
            'x1': x1, 'y1': y1, 'z1': z1,
            'changeBiome': bool(self.changeBiome),
            'strategy': 'auto',            # 默认仍走规则自动深度；矩形 Y 只作上限
            'origin': 'manual', 'manualY': y1,
            'direction': 'down', 'band': 0,
            'onlyMatching': False, 'layerDecor': False,
            'dim': self.dim,
            'noBlocks': noBlocks,
        }
        # V16 P1：厚度填了才是 fixed（服务端 v16ServerSystem 已支持 H/direction，
        # 这里不动服务端）；留空则完全走 V15 默认的 auto/down，行为不变。
        H = self._readInt('coord_h', 0)
        if H and H > 0:
            params['strategy'] = 'fixed'
            params['h'] = min(H, 64)
            params['direction'] = self.direction
        tag = (u'%s H=%d' % (self.DIR_NAMES[self.direction], params['h'])) if H and H > 0 else u'规则自动'
        self.SetStatus(u'%s：已提交矩形 [%d..%d] × [%d..%d] × [%d..%d]，%s，%s'
                       % (DIM_NAMES.get(self.dim, u'?'),
                          x0, x1, y0, y1, z0, z1, tag,
                          u'改群系类型' if self.changeBiome else u'只铺样式'))
        sys.SubmitRect(params)

    def OnClose(self, args):
        if self._isUp(args):
            sys = self._system()
            if sys:
                sys.CloseCoord()
