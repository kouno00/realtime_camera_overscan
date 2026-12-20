bl_info = {
    "name": "Realtime Camera Overscan",
    "author": "Custom Tool",
    "version": (2, 1, 9),
    "blender": (4, 2, 0),
    "location": "View3D > Sidebar (N-Panel) > Overscan",
    "description": "Adjusts camera sensor size, shift pivot, render resolution, and tilt-shift camera (XYZ Euler rotation + view_frame + focal length compensation, without moving camera location) in real time.",
    "category": "Camera",
}

import math
import bpy
import mathutils
from bpy.props import (
    BoolProperty,
    EnumProperty,
    FloatProperty,
    FloatVectorProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)
from bpy.types import AddonPreferences, Operator, Panel, PropertyGroup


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
        ("*", "Apply Button Color"): "Applyボタンの色",
        ("*", "Use Custom Apply Color"): "カスタムApply色を使用",
        ("*", "Apply Color"): "Apply色",
        ("*", "Reset Color"): "色をリセット",
        # Shift Camera translations
        ("*", "Shift Camera"): "シフトカメラ",
        ("*", "Shift X"): "シフト X",
        ("*", "Shift Y"): "シフト Y",
        ("*", "Auto H"): "水平自動",
        ("*", "Auto V"): "垂直自動",
        ("*", "Reset Shift"): "シフトをリセット",
        ("*", "Shift reset to 0."): "シフト量を0にリセットしました。",
        ("*", "Base Focal Length"): "基準焦点距離",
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

DEFAULT_APPLY_COLOR = (0.35, 0.35, 0.35)  # Standard Blender-like light gray
_IS_UPDATING = False
_ORIGINAL_ALERT_COLOR = None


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


def _get_addon_prefs(context=None):
    try:
        ctx = context or bpy.context
        addon = ctx.preferences.addons.get(__name__)
        if addon is not None:
            return addon.preferences
    except Exception:
        pass
    return None


def _apply_theme_alert_color(context=None):
    """Apply the user-selected custom color to Blender's Theme Alert color when enabled."""
    global _ORIGINAL_ALERT_COLOR
    try:
        ctx = context or bpy.context
        prefs = _get_addon_prefs(ctx)
        ui_state = ctx.preferences.themes[0].user_interface.wcol_state
        if _ORIGINAL_ALERT_COLOR is None:
            _ORIGINAL_ALERT_COLOR = tuple(ui_state.inner_alert)

        if prefs is not None and prefs.use_custom_apply_color:
            col = prefs.apply_button_color
            ui_state.inner_alert = (col[0], col[1], col[2])
        elif _ORIGINAL_ALERT_COLOR is not None:
            ui_state.inner_alert = _ORIGINAL_ALERT_COLOR
    except Exception:
        pass


def _restore_theme_alert_color(context=None):
    """Restore Blender's original Alert color when the add-on is disabled/unregistered."""
    global _ORIGINAL_ALERT_COLOR
    if _ORIGINAL_ALERT_COLOR is None:
        return
    try:
        ctx = context or bpy.context
        ui_state = ctx.preferences.themes[0].user_interface.wcol_state
        ui_state.inner_alert = _ORIGINAL_ALERT_COLOR
    except Exception:
        pass
    finally:
        _ORIGINAL_ALERT_COLOR = None


def _on_apply_color_update(self, context):
    _apply_theme_alert_color(context)
    try:
        for window in context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == 'VIEW_3D':
                    area.tag_redraw()
    except Exception:
        pass


def _get_target_camera(scene):
    if scene is None:
        return None
    cam_obj = scene.camera
    if cam_obj is not None and cam_obj.type == 'CAMERA' and cam_obj.data is not None:
        return cam_obj
    return None


def _ensure_xyz_euler_mode(cam_obj):
    """Safely switch camera rotation_mode to XYZ Euler without losing its current orientation."""
    if cam_obj.rotation_mode != 'XYZ':
        if cam_obj.rotation_mode == 'QUATERNION':
            cam_obj.rotation_euler = cam_obj.rotation_quaternion.to_euler('XYZ')
        elif cam_obj.rotation_mode == 'AXIS_ANGLE':
            axis = cam_obj.rotation_axis_angle[1:4]
            angle = cam_obj.rotation_axis_angle[0]
            cam_obj.rotation_euler = mathutils.Quaternion(axis, angle).to_euler('XYZ')
        else:
            cam_obj.rotation_euler = cam_obj.rotation_euler.to_matrix().to_euler('XYZ')
        cam_obj.rotation_mode = 'XYZ'


def _reset_delta_euler(cam_obj):
    """Ensure delta_rotation_euler is zeroed in XYZ Euler space."""
    if cam_obj.rotation_mode != 'XYZ':
        _ensure_xyz_euler_mode(cam_obj)
    delta = cam_obj.delta_rotation_euler
    if (
        not math.isclose(delta.x, 0.0, abs_tol=1e-7)
        or not math.isclose(delta.y, 0.0, abs_tol=1e-7)
        or not math.isclose(delta.z, 0.0, abs_tol=1e-7)
    ):
        cam_obj.delta_rotation_euler = mathutils.Euler((0.0, 0.0, 0.0), 'XYZ')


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
    props.base_lens = max(1.0, float(cam_data.lens))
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
        _ensure_xyz_euler_mode(cam_obj)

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

        # Base Overscan shift
        ax, ay = PIVOT_OFFSETS.get(props.pivot, (0.0, 0.0))
        ov_shift_x = (props.base_shift_x + ax * (eff_scale_x - 1.0)) / eff_scale_x
        ov_shift_y = (props.base_shift_y + (ay / base_aspect) * (eff_scale_y - 1.0)) / eff_scale_x

        # Reset lens & shift to overscan base before Shift Camera calculation
        if cam_data.type == 'PERSP' and not math.isclose(cam_data.lens, props.base_lens, rel_tol=1e-6):
            cam_data.lens = props.base_lens
        cam_data.shift_x = ov_shift_x
        cam_data.shift_y = ov_shift_y

        tilt_shift_horizontal_radian = float(props.shift_cam_x)
        tilt_shift_vertical_radian = float(props.shift_cam_y)

        # Shift Camera calculation: keeps camera location fixed, applies tilt-shift rotation
        # purely via XYZ Euler delta_rotation_euler + view_frame() shift & focal length compensation.
        if (
            not math.isclose(tilt_shift_horizontal_radian, 0.0, abs_tol=1e-7)
            or not math.isclose(tilt_shift_vertical_radian, 0.0, abs_tol=1e-7)
        ):
            _reset_delta_euler(cam_obj)
            bpy.context.view_layer.update()

            base_euler = cam_obj.rotation_euler.copy()
            base_mat_inv = base_euler.to_matrix().to_4x4().inverted()

            # Compute local-axis tilt-shift rotation matrices and compose in XYZ Euler space.
            v_axis = base_mat_inv[0].xyz.normalized()
            h_axis = base_mat_inv[1].xyz.normalized()
            v_euler = mathutils.Matrix.Rotation(tilt_shift_vertical_radian, 3, v_axis).to_euler('XYZ')
            h_euler = mathutils.Matrix.Rotation(tilt_shift_horizontal_radian, 3, h_axis).to_euler('XYZ')
            combined_delta_mat = v_euler.to_matrix() @ h_euler.to_matrix()
            cam_obj.delta_rotation_euler = combined_delta_mat.to_euler('XYZ')

            bpy.context.view_layer.update()

            center = mathutils.Vector((0.0, 0.0, 0.0))
            for t in cam_data.view_frame(scene=scene):
                center += t
            center /= 4.0
            d = center.length

            cam_data.shift_y = (
                ov_shift_y
                + math.sin(-tilt_shift_vertical_radian) * d
                + ov_shift_x * math.sin(tilt_shift_vertical_radian) * 0.1
            )
            cam_data.shift_x = (
                ov_shift_x
                + math.sin(tilt_shift_horizontal_radian) * d
                + ov_shift_y * math.sin(tilt_shift_horizontal_radian) * 0.1
            )

            lens_scale = math.cos(-tilt_shift_vertical_radian - tilt_shift_horizontal_radian)
            if cam_data.type == 'PERSP':
                cam_data.lens = max(1.0, props.base_lens * lens_scale)
        else:
            _reset_delta_euler(cam_obj)

    finally:
        _IS_UPDATING = False


def _on_enabled_update(self, context):
    scene = context.scene if context else bpy.context.scene
    if scene is None:
        return
    cam_obj = _get_target_camera(scene)
    if self.enabled:
        if cam_obj is not None:
            _ensure_xyz_euler_mode(cam_obj)
            if not self.has_base:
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


def _on_shift_cam_update(self, context):
    scene = context.scene if context else bpy.context.scene
    _apply_overscan(scene)


class OVERSCAN_AddonPreferences(AddonPreferences):
    bl_idname = __name__

    use_custom_apply_color: BoolProperty(
        name="Use Custom Apply Color",
        description="Apply the selected color below to the Apply button (off = standard light gray button color)",
        default=False,
        update=_on_apply_color_update,
    )
    apply_button_color: FloatVectorProperty(
        name="Apply Color",
        description="Choose any color for the Apply button (note: updates Blender's Alert UI color when enabled)",
        subtype='COLOR',
        size=3,
        min=0.0,
        max=1.0,
        default=DEFAULT_APPLY_COLOR,
        update=_on_apply_color_update,
    )

    def draw(self, context):
        layout = self.layout
        box = layout.box()
        box.label(text="Apply Button Color", icon='COLOR')
        row = box.row(align=True)
        row.prop(self, "use_custom_apply_color")
        if self.use_custom_apply_color:
            col_row = box.row(align=True)
            col_row.prop(self, "apply_button_color", text="Apply Color")
            col_row.operator("overscan.reset_apply_color", text="", icon='LOOP_BACK')


class OVERSCAN_OT_reset_apply_color(Operator):
    bl_idname = "overscan.reset_apply_color"
    bl_label = "Reset Color"
    bl_description = "Reset Apply button color back to default light gray"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        prefs = _get_addon_prefs(context)
        if prefs is not None:
            prefs.apply_button_color = DEFAULT_APPLY_COLOR
            _on_apply_color_update(prefs, context)
        return {'FINISHED'}


class OVERSCAN_PG_settings(PropertyGroup):
    enabled: BoolProperty(
        name="Enable Realtime Overscan",
        description="Automatically update camera sensor, shift, and render resolution when overscan changes",
        default=False,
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
    # Shift Camera properties (angle in radians)
    shift_cam_x: FloatProperty(
        name="Shift X",
        description="Horizontal tilt-shift angle (rotates camera XYZ Euler delta rotation and compensates shift & focal length without moving camera location)",
        default=0.0,
        min=-math.radians(60.0),
        max=math.radians(60.0),
        soft_min=-math.radians(60.0),
        soft_max=math.radians(60.0),
        subtype='ANGLE',
        update=_on_shift_cam_update,
    )
    shift_cam_y: FloatProperty(
        name="Shift Y",
        description="Vertical tilt-shift angle (rotates camera XYZ Euler delta rotation and compensates shift & focal length without moving camera location)",
        default=0.0,
        min=-math.radians(60.0),
        max=math.radians(60.0),
        soft_min=-math.radians(60.0),
        soft_max=math.radians(60.0),
        subtype='ANGLE',
        update=_on_shift_cam_update,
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
    base_lens: FloatProperty(
        name="Base Focal Length",
        default=50.0,
        min=1.0,
        max=5000.0,
        unit='CAMERA',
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
        if self.pivot in PIVOT_OFFSETS and props.pivot != self.pivot:
            old_ax, old_ay = PIVOT_OFFSETS.get(props.pivot, (0.0, 0.0))
            new_ax, new_ay = PIVOT_OFFSETS[self.pivot]

            base_rx = max(4, props.base_res_x)
            base_ry = max(4, props.base_res_y)
            scale_x = max(0.01, props.overscan_x / 100.0)
            scale_y = max(0.01, props.overscan_y / 100.0)
            new_rx = max(4, int(round(base_rx * scale_x)))
            new_ry = max(4, int(round(base_ry * scale_y)))
            eff_scale_x = new_rx / float(base_rx)
            eff_scale_y = new_ry / float(base_ry)
            base_aspect = base_rx / float(base_ry)

            global _IS_UPDATING
            _IS_UPDATING = True
            try:
                props.base_shift_x = props.base_shift_x + (old_ax - new_ax) * (eff_scale_x - 1.0)
                props.base_shift_y = props.base_shift_y + ((old_ay - new_ay) / base_aspect) * (eff_scale_y - 1.0)
                props.pivot = self.pivot
            finally:
                _IS_UPDATING = False

            _apply_overscan(scene)
        return {'FINISHED'}


class OVERSCAN_OT_shift_h_auto(Operator):
    bl_idname = "overscan.shift_h_auto"
    bl_label = "Auto H"
    bl_description = "Tilt Shift Horizontal Auto Detection"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _get_target_camera(context.scene) is not None

    def execute(self, context):
        scene = context.scene
        cam_obj = _get_target_camera(scene)
        if cam_obj is None:
            return {'CANCELLED'}
        props = scene.realtime_overscan
        _ensure_xyz_euler_mode(cam_obj)
        _reset_delta_euler(cam_obj)
        context.view_layer.update()
        matrix = cam_obj.rotation_euler.to_matrix()
        props.shift_cam_x = math.asin(matrix[0].xz.normalized().cross(mathutils.Vector((1.0, 0.0))))
        return {'FINISHED'}


class OVERSCAN_OT_shift_v_auto(Operator):
    bl_idname = "overscan.shift_v_auto"
    bl_label = "Auto V"
    bl_description = "Tilt Shift Vertical Auto Detection"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _get_target_camera(context.scene) is not None

    def execute(self, context):
        scene = context.scene
        cam_obj = _get_target_camera(scene)
        if cam_obj is None:
            return {'CANCELLED'}
        props = scene.realtime_overscan
        _ensure_xyz_euler_mode(cam_obj)
        _reset_delta_euler(cam_obj)
        context.view_layer.update()
        matrix = cam_obj.rotation_euler.to_matrix()
        props.shift_cam_y = math.asin(matrix[2].yz.normalized().cross(mathutils.Vector((-1.0, 0.0))))
        return {'FINISHED'}


class OVERSCAN_OT_capture_base(Operator):
    bl_idname = "overscan.capture_base"
    bl_label = "Capture Current as Base (100%)"
    bl_description = "Store current active camera sensor, focal length, shift, and scene render resolution as 100% base"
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
            props.shift_cam_x = 0.0
            props.shift_cam_y = 0.0
        finally:
            _IS_UPDATING = False

        self.report({'INFO'}, "Base values captured from active camera and scene.")
        return {'FINISHED'}


class OVERSCAN_OT_apply_now(Operator):
    bl_idname = "overscan.apply_now"
    bl_label = "Apply"
    bl_description = "Commit current overscan resolution and sensor as the new 100% base without modifying Shift Camera values"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _get_target_camera(context.scene) is not None

    def invoke(self, context, event):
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
            # Compute current overscan-only shift (excluding Shift Camera offset)
            # so Shift Camera values (shift_cam_x, shift_cam_y, base_lens) remain untouched.
            base_rx = max(4, props.base_res_x)
            base_ry = max(4, props.base_res_y)
            scale_x = max(0.01, props.overscan_x / 100.0)
            scale_y = max(0.01, props.overscan_y / 100.0)
            new_rx = max(4, int(round(base_rx * scale_x)))
            new_ry = max(4, int(round(base_ry * scale_y)))
            eff_scale_x = new_rx / float(base_rx)
            eff_scale_y = new_ry / float(base_ry)
            base_aspect = base_rx / float(base_ry)
            ax, ay = PIVOT_OFFSETS.get(props.pivot, (0.0, 0.0))
            ov_shift_x = (props.base_shift_x + ax * (eff_scale_x - 1.0)) / eff_scale_x
            ov_shift_y = (props.base_shift_y + (ay / base_aspect) * (eff_scale_y - 1.0)) / eff_scale_x

            render = scene.render
            cam_data = cam_obj.data
            props.base_res_x = max(4, int(render.resolution_x))
            props.base_res_y = max(4, int(render.resolution_y))
            props.base_sensor_width = max(0.001, float(cam_data.sensor_width))
            props.base_sensor_height = max(0.001, float(cam_data.sensor_height))
            props.base_sensor_fit = cam_data.sensor_fit
            props.base_ortho_scale = max(0.0001, float(cam_data.ortho_scale))
            props.base_shift_x = ov_shift_x
            props.base_shift_y = ov_shift_y
            # Intentionally preserve props.base_lens, props.shift_cam_x, and props.shift_cam_y
            props.has_base = True

            props.overscan_x = 100.0
            props.overscan_y = 100.0
            props.pivot = 'CENTER'
            props.link_xy = False
            props.enabled = True
        finally:
            _IS_UPDATING = False

        _apply_overscan(scene)
        self.report({'INFO'}, "Overscan applied as new 100% base and parameters reset.")
        return {'FINISHED'}


class OVERSCAN_OT_reset_shift_cam(Operator):
    bl_idname = "overscan.reset_shift_cam"
    bl_label = "Reset Shift"
    bl_description = "Reset Shift Camera X and Y amounts back to 0"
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
        global _IS_UPDATING
        _IS_UPDATING = True
        try:
            props.shift_cam_x = 0.0
            props.shift_cam_y = 0.0
        finally:
            _IS_UPDATING = False

        _apply_overscan(scene)
        self.report({'INFO'}, "Shift reset to 0.")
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
        prefs = _get_addon_prefs(context)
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

        # Apply button: double vertical height (scale_y = 2.0)
        # Defaults to standard light gray; uses custom color only when enabled in Add-on Preferences.
        apply_row = btn_col.row(align=True)
        apply_row.scale_y = 2.0
        apply_row.alert = bool(prefs is not None and prefs.use_custom_apply_color)
        apply_row.operator("overscan.apply_now", icon='CHECKMARK', depress=False)

        btn_col.operator("overscan.reset", icon='LOOP_BACK')

        # Shift Camera Section
        sc_box = layout.box()
        sc_box.label(text="Shift Camera", icon='CON_CAMERASOLVER')
        sc_col = sc_box.column(align=True)
        sc_col.enabled = props.enabled

        row_x = sc_col.row(align=True)
        row_x.prop(props, "shift_cam_x", text="Shift X")
        row_x.operator("overscan.shift_h_auto", text="Auto H")

        row_y = sc_col.row(align=True)
        row_y.prop(props, "shift_cam_y", text="Shift Y")
        row_y.operator("overscan.shift_v_auto", text="Auto V")

        sc_btn_col = sc_box.column(align=True)
        sc_btn_col.operator("overscan.reset_shift_cam", icon='LOOP_BACK')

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
        sub.prop(props, "base_lens", text="Base Focal Length")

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
            info_col.label(text=f"Focal Length: {cam_data.lens:.2f} mm")
            info_col.label(text=f"Sensor Width: {cam_data.sensor_width:.2f} mm")
        info_col.label(text=f"Shift: X {cam_data.shift_x:.4f} / Y {cam_data.shift_y:.4f}")


classes = (
    OVERSCAN_AddonPreferences,
    OVERSCAN_OT_reset_apply_color,
    OVERSCAN_PG_settings,
    OVERSCAN_OT_set_pivot,
    OVERSCAN_OT_shift_h_auto,
    OVERSCAN_OT_shift_v_auto,
    OVERSCAN_OT_capture_base,
    OVERSCAN_OT_apply_now,
    OVERSCAN_OT_reset_shift_cam,
    OVERSCAN_OT_reset,
    OVERSCAN_PT_main_panel,
)


def register():
    bpy.app.translations.register(__name__, translations_dict)
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.realtime_overscan = PointerProperty(type=OVERSCAN_PG_settings)
    _apply_theme_alert_color(bpy.context)


def unregister():
    _restore_theme_alert_color(bpy.context)
    if hasattr(bpy.types.Scene, "realtime_overscan"):
        del bpy.types.Scene.realtime_overscan
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    bpy.app.translations.unregister(__name__)


if __name__ == "__main__":
    register()
