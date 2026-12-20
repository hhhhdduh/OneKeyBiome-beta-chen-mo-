# -*- coding: utf-8 -*-
# V16 常量：群系选择器 / 可拖动 HUD / 矩形坐标面板 / 双击确认
# Python 2 (ModSDK 3.x)

MOD_NAMESPACE = 'OneKeyBiomeV16'
SERVER_SYSTEM = 'OneKeyBiomeV16ServerSystem'
CLIENT_SYSTEM = 'OneKeyBiomeV16ClientSystem'

# ---- 事件 ----
EVT_SUMMON       = 'OneKeyBiomeV16Summon'        # 生成（矩形范围）
EVT_UNDO         = 'OneKeyBiomeV16Undo'
EVT_REDO         = 'OneKeyBiomeV16Redo'
EVT_QUERY_STACK  = 'OneKeyBiomeV16QueryStack'
EVT_CLEAR_STACK  = 'OneKeyBiomeV16ClearStack'
EVT_RESULT       = 'OneKeyBiomeV16Result'
EVT_LOCATE       = 'OneKeyBiomeV16Locate'        # 查最近群系坐标
EVT_LOCATE_RESULT = 'OneKeyBiomeV16LocateResult'
EVT_TP           = 'OneKeyBiomeV16Tp'            # 一键跳转
EVT_CURRENT_POS  = 'OneKeyBiomeV16CurrentPos'    # 取玩家当前位置（坐标面板预设）
EVT_CURRENT_POS_RESULT = 'OneKeyBiomeV16CurrentPosResult'
EVT_DETECT_FLAT  = 'OneKeyBiomeV16DetectFlat'   # 超平坦判定
EVT_FLAT_RESULT  = 'OneKeyBiomeV16FlatResult'
EVT_SAMPLE_BIOMES = 'OneKeyBiomeV16SampleBiomes' # 采样世界里出现过的群系（兼容模组）
EVT_SAMPLE_RESULT = 'OneKeyBiomeV16SampleResult'
EVT_SWITCH_DIM  = 'OneKeyBiomeV16SwitchDim'   # 真的把玩家传到某个维度
EVT_DIM_RESULT  = 'OneKeyBiomeV16DimResult'

# ---- 四个界面 ----
UI_HUD_KEY  = 'onekey_hud'
UI_BROWSER_KEY = 'onekey_browser'
UI_LONG_KEY = 'onekey_longpress'
UI_COORD_KEY = 'onekey_coord'

# 补丁：一个 JSON 文件 = 一个 screen；screenDef = 文件名.画布名
UI_HUD_DEF      = 'onekeybiome_v16_hud.hud'
UI_BROWSER_DEF  = 'onekeybiome_v16_browser.browser'
UI_LONG_DEF     = 'onekeybiome_v16_longpress.longpress'
UI_COORD_DEF    = 'onekeybiome_v16_coord.coord'

UI_HUD_CLS      = 'Scripts.v16Ui.HudScreen'
UI_BROWSER_CLS  = 'Scripts.v16Ui.BrowserScreen'
UI_LONG_CLS     = 'Scripts.v16Ui.LongPressScreen'
UI_COORD_CLS    = 'Scripts.v16Ui.CoordScreen'

# ---- 三个维度（仓库：GetEntityDimensionId / ChangePlayerDimension 明确 0/1/2） ----
DIM_OVERWORLD = 0
DIM_NETHER = 1
DIM_END = 2
DIM_ORDER = (DIM_OVERWORLD, DIM_NETHER, DIM_END)   # 下拉菜单顺序：主世界 → 下界 → 末地
DIM_NAMES = {
    DIM_OVERWORLD: u'主世界',
    DIM_NETHER: u'下界',
    DIM_END: u'末地',
}
DIM_SHORT = {
    DIM_OVERWORLD: u'[主]', DIM_NETHER: u'[下界]', DIM_END: u'[末地]',
}
# ChangePlayerDimension 的 pos 是「玩家头」的位置（文档备注比设定位置低 1.62）
# 所以给的是略高的安全落点；实机请按地图改，尤其下界别落岩浆里
DIM_SAFE_POS = {
    DIM_OVERWORLD: (0, 90, 0),
    DIM_NETHER: (0, 80, 0),
    DIM_END: (0, 70, 0),
}

# ---- 群系目录 ----
BIOMES_PATH      = 'modconfigs/onekeybiome_biomes.json'
EXTRA_BIOMES_PATH = 'modconfigs/onekeybiome_extra_biomes.json'
RULES_PATH       = 'modconfigs/onekeybiome_rules.json'
EXTRA_PINNED_KEY = 'onekeybiome_v16_pinned'     # 置顶列表，存档级持久化

# ---- 撤销 / 恢复栈 ----
EXTRA_STACK_KEY = 'onekeybiome_v16_undo_stack'
EXTRA_REDO_KEY  = 'onekeybiome_v16_redo_stack'
MAX_UNDO_STACK = 8
MAX_UNDO_ALL = 8
MAX_REDO_STACK = 8
MAX_REDO_ALL = 8

# ---- 双击确认 ----
CONFIRM_WINDOW = 3.0
CONFIRM_KEYS = ('hud_undo', 'hud_redo', 'coord_generate', 'long_generate')
CONFIRM_LABELS = {
    'hud_undo':      u'撤回 1 次',
    'hud_redo':      u'恢复刚才撤掉的',
    'coord_generate': u'生成',
    'long_generate': u'生成',
}

# ---- HUD 拖动（更多自定义留待后续设计） ----
HUD_ANCHOR = 'right_middle'      # 悬浮屏幕右侧边缘
HUD_EDGE_PAD = 6                 # 吸附到右边留的边距
HUD_DRAG_TAG = 'hud_drag'        # 只有抓这个把手才拖，避免误触三个按钮
LONG_PRESS_SEC = 0.6             # 长按阈值（秒）
HUD_MORE_CUSTOM = None           # 占位：更多 HUD 自定义以后再设计，先不动

# ---- V16.1：HUD 重建重试（引擎在死亡/换维度时会先把 hud_screen 出栈） ----
HUD_RETRY_MS = 800               # 每次重试间隔（毫秒）
HUD_RETRY_MAX = 4                # 最多重建 4 次，仍失败就打 HUD CREATE FAILED

# ---- V16.3：服务端回执超时（撤回/恢复点了没动静 = 回执没到，别无限等） ----
REPLY_TIMEOUT_MS = 3000

# ---- V16.12：HUD 位置存档（按世界存，第一次进存档放左边） ----
HUD_POS_KEY = 'onekeybiome_v16_hud_pos'

# ---- 默认值 ----
DEFAULT_BIOME = 'minecraft:pale_garden'
DEFAULT_H = 3
DEFAULT_R = 16
DEFAULT_BAND = 8
DEFAULT_ORIGIN = 'surface'
DEFAULT_DIR = 'up'
DEFAULT_STRATEGY = 'auto'
DEFAULT_SCOPE = 'rect'          # V16 默认就是「起点 → 终点」矩形
DEFAULT_ONLY_MATCHING = False
DEFAULT_LAYER_DECOR = False
DEFAULT_CHANGE_BIOME = True     # ✅ 勾上 = 把指定区域改成指定群系类型
INCLUDE_SURFACE = True
SURFACE_OFFSET = 0

MAX_H = 512
MAX_R = 256
MAX_ALL_COLUMNS = 4096
MAX_SNAPSHOT_POINTS = 40000
CHUNK = 16
CELL = 4
MARGIN = 80
BATCH = 128
TICK_BUDGET = 6
WORLD_TOP = 320
WORLD_BOTTOM = -64

# ---- 超平坦启发式判定 ----
FLAT_SAMPLE_RADIUS = 48         # 采样玩家周围 ±48 格
FLAT_SAMPLE_STEP = 16
FLAT_MAX_HEIGHT_VARIANCE = 0    # 所有采样列地表高度完全一致才判超平坦

BUILTIN_RULES = {
    'version': 1,
    'default': {
        'mode': 'surface', 'depth': 3, 'max_depth': 3,
        'stratum_blocks': ['minecraft:grass_block', 'minecraft:dirt', 'minecraft:pale_moss_block'],
        'stop_blocks': ['minecraft:stone', 'minecraft:deepslate', 'minecraft:bedrock', 'minecraft:air'],
        'stop_on_air': True, 'note': u'默认：表层 3 格',
    },
    'profiles': {
        'pale_garden': {
            'mode': 'surface', 'depth': 3, 'max_depth': 3,
            'stratum_blocks': ['minecraft:grass_block', 'minecraft:dirt',
                               'minecraft:pale_moss_block', 'minecraft:coarse_dirt'],
            'stop_blocks': ['minecraft:stone', 'minecraft:deepslate',
                            'minecraft:bedrock', 'minecraft:air'],
            'stop_on_air': True, 'note': u'表层群系：草/苍白苔藓 3 格即止',
        },
        'desert': {
            'mode': 'stratum', 'depth': 8, 'max_depth': 14,
            'stratum_blocks': ['minecraft:sand', 'minecraft:sandstone',
                               'minecraft:smooth_sandstone', 'minecraft:cut_sandstone', 'minecraft:red_sand'],
            'stop_blocks': ['minecraft:stone', 'minecraft:deepslate', 'minecraft:granite',
                            'minecraft:diorite', 'minecraft:andesite', 'minecraft:bedrock', 'minecraft:air'],
            'stop_on_air': True, 'note': u'沙约 4 格 + 其下砂岩；遇石头或洞穴空气即停',
        },
    },
}

PALE_BLOCKS = {
    'moss': 'minecraft:pale_moss_block', 'carpet': 'minecraft:pale_moss_carpet',
    'flower': 'minecraft:eyeblossom', 'log': 'minecraft:pale_oak_log',
    'leaves': 'minecraft:pale_oak_leaves', 'heart': 'minecraft:creaking_heart',
}

BIOME_PROFILES = {
    'pale_garden': {'features': [], 'trees_per_chunk': 6, 'flowers_per_chunk': 5,
                    'moss_per_chunk': 10, 'temperature': 0.8, 'downfall': 0.4, 'is_rain': False},
    'default': {'features': [], 'trees_per_chunk': 3, 'flowers_per_chunk': 2,
                'moss_per_chunk': 4, 'temperature': 0.8, 'downfall': 0.4, 'is_rain': False},
}
