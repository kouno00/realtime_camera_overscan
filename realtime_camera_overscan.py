bl_info = {
    "name": "Realtime Camera Overscan",
    "author": "Custom Tool",
    "version": (1, 8, 0),
    "blender": (4, 2, 0),
    "location": "View3D > Sidebar (N-Panel) > Overscan",
    "description": "Adjusts camera sensor size, shift pivot, and render resolution by horizontal/vertical percentage in real time.",
    "category": "Camera",
}

import math
import bpy
from bpy.props import (
    BoolProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)
from bpy.types import Operator, Panel, PropertyGroup


translations_dict = {
    "ja_JP": {
        ("*", "Realtime Camera Overscan"): "リアルタイムカメラオーバースキャン",
        ("*", "Overscan"): "オーバースキャン",
        ("*", "Target Camera"): "対象カメラ",
        ("*", "Base Settings (100%)"): "基準設定 (100%)",
        ("*", "Capture Current as Base (100%)"): "現在の設定を基準(100%)として記憶",
        ("*", "Reset Overscan (100%)"): "オーバースキャンをリセット (100%)",
        ("*", "Overscan (%)"): "オーバースキャン (%)",
        ("*", "Width (%)"): "横幅 (%)",
        ("*", "Height (%)"): "縦幅 (%)",
        ("*", "Link Width & Height"): "縦横比を連動",
        ("*", "Enable Realtime Overscan"): "リアルタイムオーバースキャンを有効化",
        ("*", "Base Resolution"): "基準解像度",
        ("*", "Base Sensor"): "基準センサー",
        ("*", "Output Preview"): "出力プレビュー",
        ("*", "No active camera in scene."): "シーンにアクティブカメラがありません。",
        ("*", "Base values captured from active camera and scene."): "現在のカメラとシーンの設定を基準(100%)として記憶しました。",
        ("*", "Overscan reset to 100%."): "オーバースキャンを100%にリセットしました。",
        ("*", "Apply"): "適用",
        ("*", "Overscan applied as new 100% base and parameters reset."): "現在の画角と解像度を新しい基準(100%)として確定し、パラメータをリセットしました。",
        ("*", "The overscan setting will be finalized and reset to 100%. Do you want to continue?"): "オーバースキャン設定を確定し、100%にリセットします。続行しますか？",
        ("*", "Pivot:"): "ピボット:",
        ("*", "Top-Left"): "左上",
        ("*", "Top-Center"): "上中央",
        ("*", "Top-Right"): "右上",
        ("*", "Middle-Left"): "左中央",
        ("*", "Center"): "中央",
        ("*", "Middle-Right"): "右中央",
        ("*", "Bottom-Left"): "左下",
        ("*", "Bottom-Center"): "下中央",
        ("*", "Bottom-Right"): "右下",
    }
}


# Inverted pivot mapping:
# Selecting a box expands overscan toward that box's direction by anchoring the opposite side.
PIVOT_OFFSETS = {
    'TOP_LEFT': (0.5, -0.5),
    'TOP_CENTER': (0.0, -0.5),
    'TOP_RIGHT': (-0.5, -0.5),
    'MID_LEFT': (0.5, 0.0),
    'CENTER': (0.0, 0.0),
    'MID_RIGHT': (-0.5, 0.0),
    'BOT_LEFT': (0.5, 0.5),
    'BOT_CENTER': (0.0, 0.5),
    'BOT_RIGHT': (-0.5, 0.5),
}

PIVOT_GRID_ROWS = (
    ('TOP_LEFT', 'TOP_CENTER', 'TOP_RIGHT'),
    ('MID_LEFT', 'CENTER', 'MID_RIGHT'),
    ('BOT_LEFT', 'BOT_CENTER', 'BOT_RIGHT'),
)

PIVOT_DISPLAY_NAMES = {
    'TOP_LEFT': ("左上", "Top-Left"),
    'TOP_CENTER': ("上中央", "Top-Center"),
    'TOP_RIGHT': ("右上", "Top-Right"),
    'MID_LEFT': ("左中央", "Middle-Left"),
    'CENTER': ("中央", "Center"),
    'MID_RIGHT': ("右中央", "Middle-Right"),
    'BOT_LEFT': ("左下", "Bottom-Left"),
    'BOT_CENTER': ("下中央", "Bottom-Center"),
    'BOT_RIGHT': ("右下", "Bottom-Right"),
}


_IS_UPDATING = False
_SAVED_THEME_STATE = None


def _is_japanese_ui(context=None):
    try:
        prefs = (context or bpy.context).preferences
        view = prefs.view
        lang = getattr(view, "language", "")
        if lang in ("ja_JP", "ja"):
            return True
        if lang == "DEFAULT":
            locale = bpy.app.translations.locale
            if locale and locale.startswith("ja"):
                return True
    except Exception:
        pass
    return False


def _get_target_camera(scene):
    if scene is None:
        return None
    cam_obj = scene.camera
    if cam_obj is not None and cam_obj.type == 'CAMERA' and cam_obj.data is not None:
        return cam_obj
    return None


def _capture_base_from_scene(scene, cam_obj):
    props = scene.realtime_overscan
    render = scene.render
    cam_data = cam_obj.data

    props.base_res_x = max(4, int(render.resolution_x))
    props.base_res_y = max(4, int(render.resolution_y))
    props.base_sensor_width = max(0.001, float(cam_data.sensor_width))
    props.base_sensor_height = max(0.001, float(cam_data.sensor_height))
    props.base_sensor_fit = cam_data.sensor_fit
    props.base_ortho_scale = max(0.0001, float(cam_data.ortho_scale))
    props.base_shift_x = float(cam_data.shift_x)
    props.base_shift_y = float(cam_data.shift_y)
    props.has_base = True


def _apply_overscan(scene):
    global _IS_UPDATING
    if _IS_UPDATING or scene is None:
        return

    props = getattr(scene, "realtime_overscan", None)
    if props is None or not props.enabled:
        return

    cam_obj = _get_target_camera(scene)
    if cam_obj is None:
        return

    _IS_UPDATING = True
    try:
        if not props.has_base:
            _capture_base_from_scene(scene, cam_obj)

        scale_x = max(0.01, props.overscan_x / 100.0)
        scale_y = max(0.01, props.overscan_y / 100.0)

        base_rx = max(4, props.base_res_x)
        base_ry = max(4, props.base_res_y)

        new_rx = max(4, int(round(base_rx * scale_x)))
        new_ry = max(4, int(round(base_ry * scale_y)))

        eff_scale_x = new_rx / float(base_rx)
        eff_scale_y = new_ry / float(base_ry)

        render = scene.render
        if render.resolution_x != new_rx:
            render.resolution_x = new_rx
        if render.resolution_y != new_ry:
            render.resolution_y = new_ry

        cam_data = cam_obj.data
        base_aspect = base_rx / float(base_ry)

        fit = props.base_sensor_fit
        if fit == 'HORIZONTAL':
            eff_base_sw = props.base_sensor_width
            eff_base_sh = props.base_sensor_width / base_aspect
        elif fit == 'VERTICAL':
            eff_base_sh = props.base_sensor_height
            eff_base_sw = props.base_sensor_height * base_aspect
        else:  # 'AUTO'
            if base_aspect >= 1.0:
                eff_base_sw = props.base_sensor_width
                eff_base_sh = props.base_sensor_width / base_aspect
            else:
                eff_base_sh = props.base_sensor_width
                eff_base_sw = props.base_sensor_width * base_aspect

        new_sw = max(0.001, eff_base_sw * eff_scale_x)
        new_sh = max(0.001, eff_base_sh * eff_scale_y)

        if cam_data.sensor_fit != 'HORIZONTAL':
            cam_data.sensor_fit = 'HORIZONTAL'
        if not math.isclose(cam_data.sensor_width, new_sw, rel_tol=1e-6):
            cam_data.sensor_width = new_sw
        if not math.isclose(cam_data.sensor_height, new_sh, rel_tol=1e-6):
            cam_data.sensor_height = new_sh

        if fit == 'VERTICAL':
            eff_base_ortho_w = props.base_ortho_scale * base_aspect
        elif fit == 'AUTO' and base_aspect < 1.0:
            eff_base_ortho_w = props.base_ortho_scale * base_aspect
        else:
            eff_base_ortho_w = props.base_ortho_scale

        new_ortho_w = max(0.0001, eff_base_ortho_w * eff_scale_x)
        if not math.isclose(cam_data.ortho_scale, new_ortho_w, rel_tol=1e-6):
            cam_data.ortho_scale = new_ortho_w

        ax, ay = PIVOT_OFFSETS.get(props.pivot, (0.0, 0.0))
        new_shift_x = (props.base_shift_x + ax * (eff_scale_x - 1.0)) / eff_scale_x
        new_shift_y = (props.base_shift_y + (ay / base_aspect) * (eff_scale_y - 1.0)) / eff_scale_x

        if not math.isclose(cam_data.shift_x, new_shift_x, rel_tol=1e-6, abs_tol=1e-7):
            cam_data.shift_x = new_shift_x
        if not math.isclose(cam_data.shift_y, new_shift_y, rel_tol=1e-6, abs_tol=1e-7):
            cam_data.shift_y = new_shift_y

    finally:
        _IS_UPDATING = False


def _on_enabled_update(self, context):
    scene = context.scene if context else bpy.context.scene
    if scene is None:
        return
    cam_obj = _get_target_camera(scene)
    if self.enabled:
        if cam_obj is not None and not self.has_base:
            _capture_base_from_scene(scene, cam_obj)
        _apply_overscan(scene)


def _on_overscan_x_update(self, context):
    global _IS_UPDATING
    if _IS_UPDATING:
        return
    if self.link_xy and not math.isclose(self.overscan_y, self.overscan_x, rel_tol=1e-5):
        _IS_UPDATING = True
        try:
            self.overscan_y = self.overscan_x
        finally:
            _IS_UPDATING = False
    scene = context.scene if context else bpy.context.scene
    _apply_overscan(scene)


def _on_overscan_y_update(self, context):
    global _IS_UPDATING
    if _IS_UPDATING:
        return
    if self.link_xy and not math.isclose(self.overscan_x, self.overscan_y, rel_tol=1e-5):
        _IS_UPDATING = True
        try:
            self.overscan_x = self.overscan_y
        finally:
            _IS_UPDATING = False
    scene = context.scene if context else bpy.context.scene
    _apply_overscan(scene)


def _on_link_xy_update(self, context):
    global _IS_UPDATING
    if _IS_UPDATING:
        return
    if self.link_xy and not math.isclose(self.overscan_y, self.overscan_x, rel_tol=1e-5):
        _IS_UPDATING = True
        try:
            self.overscan_y = self.overscan_x
        finally:
            _IS_UPDATING = False
    scene = context.scene if context else bpy.context.scene
    _apply_overscan(scene)


def _on_base_param_update(self, context):
    scene = context.scene if context else bpy.context.scene
    _apply_overscan(scene)


class OVERSCAN_PG_settings(PropertyGroup):
    enabled: BoolProperty(
        name="Enable Realtime Overscan",
        description="Automatically update camera sensor, shift, and render resolution when overscan changes",
        default=True,
        update=_on_enabled_update,
    )
    pivot: EnumProperty(
        name="Pivot",
        description="Direction/side toward which overscan expands (opposite side stays anchored)",
        items=[
            ('TOP_LEFT', "Top-Left", "Expand toward top-left (anchor bottom-right)"),
            ('TOP_CENTER', "Top-Center", "Expand toward top (anchor bottom)"),
            ('TOP_RIGHT', "Top-Right", "Expand toward top-right (anchor bottom-left)"),
            ('MID_LEFT', "Middle-Left", "Expand toward left (anchor right)"),
            ('CENTER', "Center", "Expand equally from center"),
            ('MID_RIGHT', "Middle-Right", "Expand toward right (anchor left)"),
            ('BOT_LEFT', "Bottom-Left", "Expand toward bottom-left (anchor top-right)"),
            ('BOT_CENTER', "Bottom-Center", "Expand toward bottom (anchor top)"),
            ('BOT_RIGHT', "Bottom-Right", "Expand toward bottom-right (anchor top-left)"),
        ],
        default='CENTER',
        update=_on_base_param_update,
    )
    overscan_x: FloatProperty(
        name="Width (%)",
        description="Horizontal overscan percentage (100% = original framing)",
        default=100.0,
        min=10.0,
        max=500.0,
        soft_min=10.0,
        soft_max=500.0,
        step=100,
        precision=2,
        subtype='PERCENTAGE',
        update=_on_overscan_x_update,
    )
    overscan_y: FloatProperty(
        name="Height (%)",
        description="Vertical overscan percentage (100% = original framing)",
        default=100.0,
        min=10.0,
        max=500.0,
        soft_min=10.0,
        soft_max=500.0,
        step=100,
        precision=2,
        subtype='PERCENTAGE',
        update=_on_overscan_y_update,
    )
    link_xy: BoolProperty(
        name="Link Width & Height",
        description="Keep horizontal and vertical overscan percentages synchronized",
        default=False,
        update=_on_link_xy_update,
    )
    has_base: BoolProperty(
        name="Has Base Settings",
        default=False,
    )
    base_res_x: IntProperty(
        name="Base Resolution X",
        default=1920,
        min=4,
        max=65536,
        update=_on_base_param_update,
    )
    base_res_y: IntProperty(
        name="Base Resolution Y",
        default=1080,
        min=4,
        max=65536,
        update=_on_base_param_update,
    )
    base_sensor_width: FloatProperty(
        name="Base Sensor Width",
        default=36.0,
        min=0.1,
        max=500.0,
        unit='CAMERA',
        update=_on_base_param_update,
    )
    base_sensor_height: FloatProperty(
        name="Base Sensor Height",
        default=20.25,
        min=0.1,
        max=500.0,
        unit='CAMERA',
        update=_on_base_param_update,
    )
    base_sensor_fit: StringProperty(
        name="Base Sensor Fit",
        default="AUTO",
    )
    base_ortho_scale: FloatProperty(
        name="Base Ortho Scale",
        default=6.0,
        min=0.0001,
        update=_on_base_param_update,
    )
    base_shift_x: FloatProperty(
        name="Base Shift X",
        default=0.0,
        update=_on_base_param_update,
    )
    base_shift_y: FloatProperty(
        name="Base Shift Y",
        default=0.0,
        update=_on_base_param_update,
    )


class OVERSCAN_OT_set_pivot(Operator):
    bl_idname = "overscan.set_pivot"
    bl_label = "Set Overscan Pivot"
    bl_description = "Set the pivot direction for camera overscan"
    bl_options = {'REGISTER', 'UNDO'}

    pivot: StringProperty(
        name="Pivot",
        default="CENTER",
    )

    def execute(self, context):
        scene = context.scene
        props = scene.realtime_overscan
        if self.pivot in PIVOT_OFFSETS:
            props.pivot = self.pivot
        return {'FINISHED'}


class OVERSCAN_OT_capture_base(Operator):
    bl_idname = "overscan.capture_base"
    bl_label = "Capture Current as Base (100%)"
    bl_description = "Store current active camera sensor, shift, and scene render resolution as 100% base"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _get_target_camera(context.scene) is not None

    def execute(self, context):
        scene = context.scene
        cam_obj = _get_target_camera(scene)
        if cam_obj is None:
            self.report({'WARNING'}, "No active camera in scene.")
            return {'CANCELLED'}

        global _IS_UPDATING
        _IS_UPDATING = True
        try:
            _capture_base_from_scene(scene, cam_obj)
            props = scene.realtime_overscan
            props.overscan_x = 100.0
            props.overscan_y = 100.0
        finally:
            _IS_UPDATING = False

        self.report({'INFO'}, "Base values captured from active camera and scene.")
        return {'FINISHED'}


class OVERSCAN_OT_apply_now(Operator):
    bl_idname = "overscan.apply_now"
    bl_label = "Apply"
    bl_description = "Commit current camera framing and resolution as the new 100% base and reset panel parameters"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _get_target_camera(context.scene) is not None

    def invoke(self, context, event):
        # Wide confirmation dialog so the full English/Japanese prompt fits cleanly on a single line
        width = 480 if _is_japanese_ui(context) else 520
        return context.window_manager.invoke_props_dialog(self, width=width)

    def draw(self, context):
        layout = self.layout
        row = layout.row()
        if _is_japanese_ui(context):
            row.label(
                text="オーバースキャン設定を確定し、100%にリセットします。続行しますか？",
                icon='QUESTION',
                translate=False,
            )
        else:
            row.label(
                text="The overscan setting will be finalized and reset to 100%. Do you want to continue?",
                icon='QUESTION',
                translate=False,
            )

    def execute(self, context):
        scene = context.scene
        cam_obj = _get_target_camera(scene)
        if cam_obj is None:
            self.report({'WARNING'}, "No active camera in scene.")
            return {'CANCELLED'}

        props = scene.realtime_overscan

        if not props.enabled:
            global _IS_UPDATING
            _IS_UPDATING = True
            try:
                props.enabled = True
            finally:
                _IS_UPDATING = False
            _apply_overscan(scene)

        _IS_UPDATING = True
        try:
            _capture_base_from_scene(scene, cam_obj)
            props.overscan_x = 100.0
            props.overscan_y = 100.0
            props.pivot = 'CENTER'
            props.link_xy = False
            props.enabled = True
        finally:
            _IS_UPDATING = False

        self.report({'INFO'}, "Overscan applied as new 100% base and parameters reset.")
        return {'FINISHED'}


class OVERSCAN_OT_reset(Operator):
    bl_idname = "overscan.reset"
    bl_label = "Reset Overscan (100%)"
    bl_description = "Reset overscan width and height back to 100%"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _get_target_camera(context.scene) is not None

    def execute(self, context):
        scene = context.scene
        cam_obj = _get_target_camera(scene)
        if cam_obj is None:
            self.report({'WARNING'}, "No active camera in scene.")
            return {'CANCELLED'}

        props = scene.realtime_overscan
        if not props.has_base:
            _capture_base_from_scene(scene, cam_obj)

        global _IS_UPDATING
        _IS_UPDATING = True
        try:
            props.overscan_x = 100.0
            props.overscan_y = 100.0
        finally:
            _IS_UPDATING = False

        _apply_overscan(scene)
        self.report({'INFO'}, "Overscan reset to 100%.")
        return {'FINISHED'}


def _set_apply_button_theme_color(context):
    """Set high-contrast warm amber/orange colors for the Apply button."""
    global _SAVED_THEME_STATE
    try:
        theme = context.preferences.themes[0]
        wcol = theme.user_interface.wcol_tool
        if _SAVED_THEME_STATE is None:
            _SAVED_THEME_STATE = {
                "inner": tuple(wcol.inner),
                "inner_sel": tuple(wcol.inner_sel),
                "outline": tuple(wcol.outline),
                "outline_sel": tuple(wcol.outline_sel),
                "text": tuple(wcol.text),
                "text_sel": tuple(wcol.text_sel),
                "shaded": bool(wcol.shaded),
                "shadetop": int(wcol.shadetop),
                "shadedown": int(wcol.shadedown),
            }
        # High-visibility warm burnt-orange/amber button fill with bright hover highlight and crisp white text
        wcol.inner = (0.58, 0.24, 0.04, 1.0)
        wcol.inner_sel = (0.76, 0.34, 0.07, 1.0)
        wcol.outline = (0.95, 0.52, 0.16, 1.0)
        wcol.outline_sel = (1.0, 0.72, 0.32, 1.0)
        wcol.text = (1.0, 1.0, 1.0, 1.0)
        wcol.text_sel = (1.0, 1.0, 0.92, 1.0)
        wcol.shaded = True
        wcol.shadetop = 18
        wcol.shadedown = -18
    except Exception:
        pass


def _restore_apply_button_theme_color(context):
    """Restore original Tool button theme colors."""
    global _SAVED_THEME_STATE
    if _SAVED_THEME_STATE is None:
        return
    try:
        theme = context.preferences.themes[0]
        wcol = theme.user_interface.wcol_tool
        wcol.inner = _SAVED_THEME_STATE["inner"]
        wcol.inner_sel = _SAVED_THEME_STATE["inner_sel"]
        wcol.outline = _SAVED_THEME_STATE["outline"]
        wcol.outline_sel = _SAVED_THEME_STATE["outline_sel"]
        wcol.text = _SAVED_THEME_STATE["text"]
        wcol.text_sel = _SAVED_THEME_STATE["text_sel"]
        wcol.shaded = _SAVED_THEME_STATE["shaded"]
        wcol.shadetop = _SAVED_THEME_STATE["shadetop"]
        wcol.shadedown = _SAVED_THEME_STATE["shadedown"]
    except Exception:
        pass
    finally:
        _SAVED_THEME_STATE = None


class OVERSCAN_PT_main_panel(Panel):
    bl_label = "Realtime Camera Overscan"
    bl_idname = "OVERSCAN_PT_main_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Overscan"

    def draw_pivot_grid(self, layout, props):
        pivot_box = layout.box()
        pivot_box.label(text="Pivot:")

        grid_col = pivot_box.column(align=False)
        for row_keys in PIVOT_GRID_ROWS:
            row = grid_col.row(align=False)
            row.scale_y = 1.25
            for key in row_keys:
                is_selected = (props.pivot == key)
                op = row.operator(
                    "overscan.set_pivot",
                    text="",
                    depress=is_selected,
                )
                op.pivot = key

        jp_name, en_name = PIVOT_DISPLAY_NAMES.get(props.pivot, ("中央", "Center"))
        info_row = pivot_box.row(align=True)
        info_row.alignment = 'CENTER'
        info_row.label(text=f"{jp_name} / {en_name}", translate=False)

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        props = scene.realtime_overscan
        cam_obj = _get_target_camera(scene)

        # Header / Active Camera Status
        box = layout.box()
        row = box.row(align=True)
        row.prop(props, "enabled", icon='RESTRICT_RENDER_OFF' if props.enabled else 'RESTRICT_RENDER_ON')

        cam_row = box.row(align=True)
        cam_row.label(text="Target Camera", icon='CAMERA_DATA')
        cam_row.prop(scene, "camera", text="")

        if cam_obj is None:
            warn_box = layout.box()
            warn_box.label(text="No active camera in scene.", icon='ERROR')
            return

        # 9-Point Pivot Selector Box
        self.draw_pivot_grid(layout, props)

        # Overscan Percentage Controls
        ov_box = layout.box()
        header_row = ov_box.row(align=True)
        header_row.label(text="Overscan (%)", icon='FULLSCREEN_ENTER')
        header_row.prop(
            props,
            "link_xy",
            text="",
            icon='LINKED' if props.link_xy else 'UNLINKED',
        )

        col = ov_box.column(align=True)
        col.enabled = props.enabled
        col.prop(props, "overscan_x")
        col.prop(props, "overscan_y")

        btn_col = ov_box.column(align=True)

        # Apply button: double vertical height (scale_y = 2.0) and high-contrast warm amber theme
        apply_row = btn_col.row(align=True)
        apply_row.scale_y = 2.0
        _set_apply_button_theme_color(context)
        try:
            apply_row.operator("overscan.apply_now", icon='CHECKMARK')
        finally:
            _restore_apply_button_theme_color(context)

        btn_col.operator("overscan.reset", icon='LOOP_BACK')

        # Base Settings (100% Reference)
        base_box = layout.box()
        base_box.label(text="Base Settings (100%)", icon='SETTINGS')
        base_box.operator("overscan.capture_base", icon='EYEDROPPER')

        sub = base_box.column(align=True)
        sub.use_property_split = True
        sub.use_property_decorate = False

        res_col = sub.column(align=True)
        res_col.prop(props, "base_res_x", text="Base Resolution X")
        res_col.prop(props, "base_res_y", text="Y")

        sub.prop(props, "base_sensor_width", text="Base Sensor")

        # Live Output Preview
        prev_box = layout.box()
        prev_box.label(text="Output Preview", icon='RENDER_RESULT')
        render = scene.render
        cam_data = cam_obj.data
        info_col = prev_box.column(align=True)
        info_col.label(text=f"Resolution: {render.resolution_x} x {render.resolution_y} px")
        if cam_data.type == 'ORTHO':
            info_col.label(text=f"Ortho Scale: {cam_data.ortho_scale:.3f}")
        else:
            info_col.label(text=f"Sensor Width: {cam_data.sensor_width:.2f} mm")
        info_col.label(text=f"Shift: X {cam_data.shift_x:.4f} / Y {cam_data.shift_y:.4f}")


classes = (
    OVERSCAN_PG_settings,
    OVERSCAN_OT_set_pivot,
    OVERSCAN_OT_capture_base,
    OVERSCAN_OT_apply_now,
    OVERSCAN_OT_reset,
    OVERSCAN_PT_main_panel,
)


def register():
    bpy.app.translations.register(__name__, translations_dict)
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.realtime_overscan = PointerProperty(type=OVERSCAN_PG_settings)


def unregister():
    _restore_apply_button_theme_color(bpy.context)
    if hasattr(bpy.types.Scene, "realtime_overscan"):
        del bpy.types.Scene.realtime_overscan
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    bpy.app.translations.unregister(__name__)


if __name__ == "__main__":
    register()
