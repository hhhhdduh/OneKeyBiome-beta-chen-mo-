# -*- coding: utf-8 -*-
# V16 手感层：缓动 + 插值 + 逐帧推进（纯 Python 2，零第三方依赖）
#
# 来源：按《万金油 UI 手感脚本模板》的数学核心重写为等价精简层。
# 不 import QuModLibs / QEScreenNode —— 本项目基类是裸 ScreenNode
# （modMain.py 注册的是 clientApi.GetScreenNodeCls()），强行换基类会破坏四屏注册。
# 注解式 @OnClick / QGridAdapter 属 QuModLibs 框架，本层不实现，也不假装可用。
#
# 铁律：JSON 定死外观，脚本决定手感。动画 = 插值 × 缓动 × 逐帧。
# 逐帧节奏取 dt=1/30：仓库「自定义UI/UI界面.md」Update 原文「客户端每帧调用，1秒有30帧」；
# 模板表格写「60fps」但 update(dt=0.033) 注释写「约等于 30fps」——按 30fps 才不快一倍。
from math import cos

TICK_DT = 1.0 / 30.0


class QEasingData(object):
    """缓动四元组：t=当前时间 b=起始值 c=变化量 d=总时长"""

    def __init__(self, t=0.0, b=0.0, c=1.0, d=0.8):
        self.t, self.b, self.c, self.d = t, b, c, d


class EasingMode(object):

    @staticmethod
    def Linear(data):
        if data.d <= 0:
            return data.b + data.c
        return data.b + data.c * (data.t / data.d)

    @staticmethod
    def EaseInSide(data):
        """余弦缓入：起步慢、越走越快。"""
        if data.d <= 0:
            return data.b + data.c
        return -data.c * cos(data.t / data.d * (3.141592653589793 / 2.0)) + data.c + data.b

    @staticmethod
    def EaseOutQuad(data):
        """二次缓出：起步快、末尾稳稳停住（默认，最常用）。"""
        if data.d <= 0:
            return data.b + data.c
        t = data.t / data.d
        return -data.c * t * (t - 2.0) + data.b


class QTransform(object):
    """通用变换基类：每帧 update(dt) 推进，播完返回 -1 并触发回调。"""

    def __init__(self, fromValue, toValue, useTime=1.0, mode=EasingMode.EaseOutQuad):
        self._from = float(fromValue)
        self._move = float(toValue) - float(fromValue)
        self._useTime = float(useTime)
        self._nowTime = 0.0
        self._mode = mode or EasingMode.EaseOutQuad
        self._cb = lambda *_: None
        self._node = None
        self._path = ''
        self._tag = ''          # 同路径上 pos/size/alpha 并存时，按 tag 精确取消

    def bind(self, uiNode, path):
        """绑定 ScreenNode + 控件路径，返回 self 方便链式。"""
        self._node, self._path = uiNode, path
        return self

    def setCallback(self, cb):
        self._cb = cb or (lambda *_: None)
        return self

    def getRatio(self):
        if self._useTime <= 0:
            return 1.0
        return self._mode(QEasingData(self._nowTime, 0.0, 1.0, self._useTime))

    def getValue(self):
        return self._from + self.getRatio() * self._move

    def ctrl(self):
        if not self._node or not self._path:
            return None
        try:
            return self._node.GetBaseUIControl(self._path)
        except Exception:
            return None

    def onUpdate(self):
        pass    # 子类重写：把 getValue() 写进控件

    def update(self, dt=TICK_DT):
        self._nowTime += dt
        if self._nowTime >= self._useTime:
            self._nowTime = self._useTime
            try:
                self.onUpdate()          # 末帧一定写到终值，不留残差
            except Exception:
                pass
            cb = self._cb
            self._cb = lambda *_: None
            try:
                cb()
            except Exception:
                pass
            return -1
        try:
            self.onUpdate()
        except Exception:
            pass
        return 0


class QPosTransform(QTransform):
    """滑入滑出：SetPosition 对所有控件可用。"""

    def __init__(self, startPos, toPos, useTime=0.45, **kw):
        QTransform.__init__(self, 0.0, 1.0, useTime, **kw)
        self.start, self.to = tuple(startPos), tuple(toPos)

    def onUpdate(self):
        c = self.ctrl()
        if not c:
            return
        r = self.getRatio()
        c.SetPosition((self.start[0] + (self.to[0] - self.start[0]) * r,
                       self.start[1] + (self.to[1] - self.start[1]) * r))


class QAlphaTransform(QTransform):
    """淡入淡出：仓库 SetAlpha 备注「仅对 image 和 label 控件生效」。
    只挂在 label / image 上；挂 panel 上不会报错但也没效果。"""

    def onUpdate(self):
        c = self.ctrl()
        if c:
            c.SetAlpha(self.getValue())


class QSizeTransform(QTransform):
    """缩放：SetSize(size, resizeChildren=False)。"""

    def __init__(self, startSize, toSize, useTime=0.28, resizeChildren=False, **kw):
        QTransform.__init__(self, 0.0, 1.0, useTime, **kw)
        self.start, self.to = tuple(startSize), tuple(toSize)
        self.resz = bool(resizeChildren)

    def onUpdate(self):
        c = self.ctrl()
        if not c:
            return
        r = self.getRatio()
        c.SetSize((self.start[0] + (self.to[0] - self.start[0]) * r,
                   self.start[1] + (self.to[1] - self.start[1]) * r),
                  self.resz)


class QTypeWriter(QTransform):
    """打字机逐字显示（仅文字控件）。"""

    def __init__(self, text, useTime=0.6, childPath='', **kw):
        QTransform.__init__(self, 0.0, 1.0, useTime, **kw)
        self.text, self.childPath, self.lastLen = text, childPath, -1

    def onUpdate(self):
        c = self.ctrl()
        if not c:
            return
        n = int(round(self.getRatio() * len(self.text)))
        if n == self.lastLen:
            return
        self.lastLen = n
        try:
            c.asLabel().SetText(self.text[:n])
        except Exception:
            pass


class QNullAnimNode(QTransform):
    """空节点：不碰控件，专门当延时 / 结束回调。"""

    def __init__(self, useTime=0.2, **kw):
        QTransform.__init__(self, 0.0, 1.0, useTime, **kw)


class QAnimManager(object):
    """动画队列托管：play / tick / clear。
    由 ScreenNode.Update() 官方逐帧钩子每帧驱动（客户端每帧调用，1秒30帧，dt=1/30），
    经 _BaseScreen.Update() -> TickAnims() 推进；不再走客户端系统事件广播。"""

    def __init__(self, uiNode):
        self.node = uiNode
        self.anims = []
        self._dead = False

    def play(self, *anims):
        if self._dead:
            return
        for a in anims:
            if a:
                a.bind(self.node, getattr(a, '_path', '') or '')
                self.anims.append(a)

    def bindPlay(self, path, *anims):
        """给一组动画统一绑路径再入队。"""
        if self._dead:
            return
        for a in anims:
            if a:
                a.bind(self.node, path)
                self.anims.append(a)

    def tick(self, dt=TICK_DT):
        if self._dead or not self.anims:
            return
        cur = self.anims
        self.anims = []         # 结束回调里 play 的新动画先落这里
        alive = []
        for a in cur:
            try:
                if a.update(dt) != -1:
                    alive.append(a)
            except Exception as e:
                # 原为 except: pass，异常全被吞掉，实机看不到动画为什么不动
                print('[OneKeyV16.11] ANIM UPDATE FAILED path=%s err=%s'
                      % (getattr(a, '_path', '?'), e))
        self.anims = alive + self.anims

    def cancel(self, path=None):
        """按控件路径取消旧动画（连点时避免两条动画抢同一控件）。
        path=None 表示清空整个队列。"""
        if path is None:
            self.anims = []
        else:
            self.anims = [a for a in self.anims if getattr(a, '_path', '') != path]

    def cancelTag(self, tag):
        """按 tag 取消：同路径上位置/尺寸/透明度三种动画可并存，只替换同类。"""
        self.anims = [a for a in self.anims if getattr(a, '_tag', '') != tag]

    def clear(self):
        """RAII 清理：Destroy() 里调，停掉所有动画、解掉回调引用。"""
        for a in self.anims:
            try:
                a._cb = lambda *_: None
                a._node = None
            except Exception:
                pass
        self.anims = []
        self._dead = True

    def count(self):
        return len(self.anims)
