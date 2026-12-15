#!/usr/bin/env python3
import math
import os
import signal
import sys

if __name__ == '__main__' and os.geteuid() == 0:
    print('Fan Control must run as a regular user.', file=sys.stderr)
    raise SystemExit(1)

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Gtk, Adw, GLib
try:
    gi.require_version('GLibUnix', '2.0')
    from gi.repository import GLibUnix
    _signal_add = GLibUnix.signal_add
except (ImportError, ValueError):
    _signal_add = GLib.unix_signal_add  # older GLib
from fan_commands import FanCommands, FanSliderDebounce, NOT_INSTALLED
from sensors import get_cpu_temp, get_fan_rpm, get_gpu_name, get_gpu_state, get_gpu_temp
from settings import load_settings, save_settings

INSTALLED_HELPER = '/usr/local/libexec/alienware-fan-control/fan-helper'
HELPER = INSTALLED_HELPER if os.path.exists(INSTALLED_HELPER) else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), 'fan_helper.sh',
)
CPU_COLOR = (0.216, 0.540, 0.867)
GPU_COLOR = (0.114, 0.620, 0.459)
MAX_RPM   = 7000

# Fixed presets: (cpu %, gpu %, laptop profile, badge label). 'auto' leaves the fans to the laptop.
PRESETS = {
    'auto':        (None, None, 'balanced',    'Auto'),
    'quiet':       (20,   20,   'quiet',       'Quiet'),
    'balanced':    (50,   50,   'balanced',    'Balanced'),
    'performance': (80,   80,   'performance', 'Performance'),
    'gameshift':   (100,  100,  'gameshift',   'Game Shift'),
}

class FanGauge(Gtk.DrawingArea):
    def __init__(self, color):
        super().__init__()
        self.color   = color
        self.percent = 0
        self.rpm     = 0
        self.set_size_request(170, 170)
        self.set_draw_func(self.draw)

    def set_value(self, percent, rpm):
        self.percent = max(0, min(100, percent))
        self.rpm     = rpm
        self.queue_draw()

    def draw(self, widget, cr, w, h):
        cx, cy = w/2, h/2
        r      = min(w,h)/2 - 18
        start  = math.pi * 0.75
        end    = math.pi * 2.25
        span   = end - start

        cr.set_line_width(11)
        cr.set_line_cap(1)

        cr.set_source_rgba(0.5, 0.5, 0.5, 0.18)
        cr.arc(cx, cy, r, start, end)
        cr.stroke()

        if self.percent > 0:
            r2, g2, b2 = self.color
            cr.set_source_rgba(r2, g2, b2, 0.85)
            cr.arc(cx, cy, r, start, start + span * self.percent / 100)
            cr.stroke()

        cr.select_font_face('Sans', 0, 1)
        cr.set_font_size(22)
        cr.set_source_rgba(0.95, 0.95, 0.95, 1)
        t = f'{self.rpm:,}'
        e = cr.text_extents(t)
        cr.move_to(cx - e.width/2 - e.x_bearing, cy - 6)
        cr.show_text(t)

        cr.set_font_size(11)
        cr.set_source_rgba(0.55, 0.55, 0.55, 1)
        e2 = cr.text_extents('RPM')
        cr.move_to(cx - e2.width/2 - e2.x_bearing, cy + 13)
        cr.show_text('RPM')

        cr.set_font_size(13)
        cr.set_source_rgb(*self.color)
        pt = f'{self.percent}%'
        e3 = cr.text_extents(pt)
        cr.move_to(cx - e3.width/2 - e3.x_bearing, cy + 33)
        cr.show_text(pt)


class RpmGraph(Gtk.DrawingArea):
    HISTORY = 60

    def __init__(self):
        super().__init__()
        self.cpu_hist = []
        self.gpu_hist = []
        self.set_size_request(-1, 120)
        self.set_hexpand(True)
        self.set_draw_func(self.draw)

    def push(self, cpu_rpm, gpu_rpm):
        self.cpu_hist.append(cpu_rpm)
        self.gpu_hist.append(gpu_rpm)
        if len(self.cpu_hist) > self.HISTORY:
            self.cpu_hist.pop(0)
            self.gpu_hist.pop(0)
        self.queue_draw()

    def draw(self, widget, cr, w, h):
        pad_l, pad_r, pad_t, pad_b = 46, 10, 8, 6
        gw = w - pad_l - pad_r
        gh = h - pad_t - pad_b
        rpm_min, rpm_max = 0, MAX_RPM

        cr.set_line_width(0.5)
        cr.set_font_size(9)
        for rpm in (2000, 4000, 6000):
            y = pad_t + gh - rpm / rpm_max * gh
            cr.set_source_rgba(0.5, 0.5, 0.5, 0.15)
            cr.move_to(pad_l, y)
            cr.line_to(pad_l + gw, y)
            cr.stroke()
            cr.set_source_rgba(0.5, 0.5, 0.5, 0.55)
            lbl = f'{rpm//1000}k'
            e = cr.text_extents(lbl)
            cr.move_to(pad_l - e.width - 4, y + e.height / 2)
            cr.show_text(lbl)

        def draw_line(history, color):
            if len(history) < 2:
                return
            r, g, b = color
            cr.set_source_rgba(r, g, b, 0.85)
            cr.set_line_width(1.8)
            for i, rpm in enumerate(history):
                x = pad_l + i / (self.HISTORY - 1) * gw
                y = pad_t + gh - max(0, min(rpm, rpm_max)) / rpm_max * gh
                if i == 0:
                    cr.move_to(x, y)
                else:
                    cr.line_to(x, y)
            cr.stroke()

        draw_line(self.cpu_hist, CPU_COLOR)
        draw_line(self.gpu_hist, GPU_COLOR)

        cr.set_font_size(10)
        for i, (label, color) in enumerate([('CPU', CPU_COLOR), ('GPU', GPU_COLOR)]):
            r, g, b = color
            cr.set_source_rgba(r, g, b, 0.9)
            cr.move_to(pad_l + 6 + i * 55, pad_t + 11)
            cr.show_text(f'● {label}')


class TempGraph(Gtk.DrawingArea):
    HISTORY = 60

    def __init__(self):
        super().__init__()
        self.cpu_hist = []
        self.gpu_hist = []
        self.set_size_request(-1, 120)
        self.set_hexpand(True)
        self.set_draw_func(self.draw)

    def push(self, cpu_temp, gpu_temp):
        self.cpu_hist.append(cpu_temp)
        self.gpu_hist.append(gpu_temp)
        if len(self.cpu_hist) > self.HISTORY:
            self.cpu_hist.pop(0)
            self.gpu_hist.pop(0)
        self.queue_draw()

    def draw(self, widget, cr, w, h):
        pad_l, pad_r, pad_t, pad_b = 34, 10, 8, 6
        gw = w - pad_l - pad_r
        gh = h - pad_t - pad_b
        temp_min, temp_max = 20, 110

        # grid lines + y-axis labels
        cr.set_line_width(0.5)
        cr.set_font_size(9)
        for temp in (40, 60, 80, 100):
            y = pad_t + gh - (temp - temp_min) / (temp_max - temp_min) * gh
            cr.set_source_rgba(0.5, 0.5, 0.5, 0.15)
            cr.move_to(pad_l, y)
            cr.line_to(pad_l + gw, y)
            cr.stroke()
            cr.set_source_rgba(0.5, 0.5, 0.5, 0.55)
            lbl = f'{temp}°'
            e = cr.text_extents(lbl)
            cr.move_to(pad_l - e.width - 4, y + e.height / 2)
            cr.show_text(lbl)

        def draw_line(history, color):
            if len(history) < 2:
                return
            r, g, b = color
            cr.set_source_rgba(r, g, b, 0.85)
            cr.set_line_width(1.8)
            for i, temp in enumerate(history):
                x = pad_l + i / (self.HISTORY - 1) * gw
                y = pad_t + gh - (temp - temp_min) / (temp_max - temp_min) * gh
                y = max(pad_t, min(pad_t + gh, y))
                if i == 0:
                    cr.move_to(x, y)
                else:
                    cr.line_to(x, y)
            cr.stroke()

        draw_line(self.cpu_hist, CPU_COLOR)
        draw_line(self.gpu_hist, GPU_COLOR)

        # legend
        cr.set_font_size(10)
        for i, (label, color) in enumerate([('CPU', CPU_COLOR), ('GPU', GPU_COLOR)]):
            r, g, b = color
            cr.set_source_rgba(r, g, b, 0.9)
            cr.move_to(pad_l + 6 + i * 55, pad_t + 11)
            cr.show_text(f'● {label}')


class FanApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id='com.hbwal.fancontrol')
        self.connect('activate', self.on_activate)
        self.manual_mode = False
        self.win = None
        self.commands = FanCommands(HELPER)
        self.slider_debounce = FanSliderDebounce(GLib.timeout_add, GLib.source_remove, self.send_manual_speed)
        self.settings = load_settings()
        self.closing = False

    def on_activate(self, app):
        if self.win is not None:
            self.win.present()
            return
        self.win = Adw.ApplicationWindow(application=app)
        self.win.connect('close-request', self.on_window_close)
        for signum in (signal.SIGINT, signal.SIGTERM):
            _signal_add(GLib.PRIORITY_DEFAULT, signum, self.on_exit_signal)
        self.win.set_title('Fan Control')
        self.win.set_default_size(520, 760)
        self.win.set_size_request(420, 500)
        self.win.set_resizable(True)

        tb = Adw.ToolbarView()
        header = Adw.HeaderBar()
        header.pack_end(self.create_settings_menu())
        tb.add_top_bar(header)
        self.helper_banner = Adw.Banner()
        tb.add_top_bar(self.helper_banner)
        if HELPER != INSTALLED_HELPER:
            self.show_helper_result(NOT_INSTALLED)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        root.set_margin_start(16)
        root.set_margin_end(16)
        root.set_margin_top(8)
        root.set_margin_bottom(16)

        # Title row
        tr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        tb2 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        tb2.set_hexpand(True)
        t1 = Gtk.Label(label='Fan control')
        t1.set_halign(Gtk.Align.START)
        t1.add_css_class('title-2')
        gpu_name = get_gpu_name()
        model_title = f'Alienware 16X Aurora · {gpu_name}' if gpu_name else 'Alienware 16X Aurora'
        t2 = Gtk.Label(label=model_title)
        t2.set_max_width_chars(44)
        t2.set_wrap(True)
        t2.set_halign(Gtk.Align.START)
        t2.add_css_class('caption')
        t2.add_css_class('dim-label')
        tb2.append(t1)
        tb2.append(t2)
        self.mode_badge = Gtk.Label(label='Auto')
        self.mode_badge.add_css_class('tag')
        tr.append(tb2)
        tr.append(self.mode_badge)
        root.append(tr)

        # Gauges row
        gbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.slider_handlers = {}
        for side in ('cpu', 'gpu'):
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            card.add_css_class('card')
            card.set_hexpand(True)

            hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
            hdr.set_margin_start(12)
            hdr.set_margin_end(12)
            hdr.set_margin_top(12)

            lbl = Gtk.Label(label='CPU fan' if side=='cpu' else 'GPU fan')
            lbl.set_halign(Gtk.Align.START)
            lbl.set_hexpand(True)
            lbl.add_css_class('caption')
            lbl.add_css_class('dim-label')

            badge = Gtk.Label(label='--°C')
            badge.add_css_class('tag')
            badge.add_css_class('success')

            hdr.append(lbl)
            hdr.append(badge)
            card.append(hdr)

            gauge = FanGauge(CPU_COLOR if side=='cpu' else GPU_COLOR)
            gauge.set_halign(Gtk.Align.CENTER)
            card.append(gauge)

            slider = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
            slider.set_value(50)
            slider.set_margin_start(12)
            slider.set_margin_end(12)
            slider.set_margin_bottom(12)
            slider.add_mark(0, Gtk.PositionType.BOTTOM, '0%')
            slider.add_mark(50, Gtk.PositionType.BOTTOM, '50%')
            slider.add_mark(100, Gtk.PositionType.BOTTOM, '100%')
            self.slider_handlers[side] = slider.connect('value-changed', self.on_slider_changed, side)
            card.append(slider)

            gbox.append(card)

            if side == 'cpu':
                self.cpu_badge  = badge
                self.cpu_gauge  = gauge
                self.cpu_slider = slider
            else:
                self.gpu_badge  = badge
                self.gpu_gauge  = gauge
                self.gpu_slider = slider

        root.append(gbox)

        # Presets
        pcard = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        pcard.add_css_class('card')
        pl = Gtk.Label(label='Presets')
        pl.set_halign(Gtk.Align.START)
        pl.add_css_class('caption')
        pl.add_css_class('dim-label')
        pl.set_margin_start(12)
        pl.set_margin_top(12)
        pcard.append(pl)

        prow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        prow.set_homogeneous(True)
        prow.set_margin_start(12)
        prow.set_margin_end(12)
        prow.set_margin_bottom(12)

        self.preset_btns = {}
        for key, label in [('auto','Auto'),('quiet','Quiet'),('balanced','Balanced'),('performance','Performance'),('gameshift','Game Shift')]:
            btn = Gtk.Button(label=label)
            btn.connect('clicked', self.on_preset, key)
            prow.append(btn)
            self.preset_btns[key] = btn

        pcard.append(prow)
        root.append(pcard)

        # Stats row
        scard = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        scard.add_css_class('card')
        self.stat_labels = {}
        for i, (key, label) in enumerate([('cpu_rpm','CPU RPM'),('gpu_rpm','GPU RPM'),('cpu_temp','CPU temp'),('gpu_temp','GPU temp')]):
            sb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            sb.set_hexpand(True)
            sb.set_margin_top(12)
            sb.set_margin_bottom(12)
            if i > 0:
                scard.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))
            l = Gtk.Label(label=label)
            l.add_css_class('caption')
            l.add_css_class('dim-label')
            l.set_halign(Gtk.Align.CENTER)
            v = Gtk.Label(label='--')
            v.add_css_class('title-4')
            v.set_halign(Gtk.Align.CENTER)
            sb.append(l)
            sb.append(v)
            scard.append(sb)
            self.stat_labels[key] = v
        root.append(scard)

        # Temperature graph
        gcard = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        gcard.add_css_class('card')
        gl = Gtk.Label(label='Temperature history  (2 min)')
        gl.set_halign(Gtk.Align.START)
        gl.add_css_class('caption')
        gl.add_css_class('dim-label')
        gl.set_margin_start(12)
        gl.set_margin_top(12)
        gcard.append(gl)
        self.temp_graph = TempGraph()
        self.temp_graph.set_margin_start(8)
        self.temp_graph.set_margin_end(8)
        self.temp_graph.set_margin_top(4)
        self.temp_graph.set_margin_bottom(10)
        gcard.append(self.temp_graph)
        self.temp_card = gcard
        self.temp_card.set_visible(self.settings['show_temp_graph'])
        root.append(gcard)

        # RPM graph
        rcard = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        rcard.add_css_class('card')
        rl = Gtk.Label(label='Fan RPM history  (2 min)')
        rl.set_halign(Gtk.Align.START)
        rl.add_css_class('caption')
        rl.add_css_class('dim-label')
        rl.set_margin_start(12)
        rl.set_margin_top(12)
        rcard.append(rl)
        self.rpm_graph = RpmGraph()
        self.rpm_graph.set_margin_start(8)
        self.rpm_graph.set_margin_end(8)
        self.rpm_graph.set_margin_top(4)
        self.rpm_graph.set_margin_bottom(10)
        rcard.append(self.rpm_graph)
        self.rpm_card = rcard
        self.rpm_card.set_visible(self.settings['show_rpm_graph'])
        root.append(rcard)

        scroller = Gtk.ScrolledWindow(
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            vscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
        )
        scroller.set_child(root)
        tb.set_content(scroller)
        self.win.set_content(tb)
        self.win.present()

        self.restore_saved_mode()
        self.update_sensors()
        GLib.timeout_add(2000, self.update_sensors)

    def create_settings_menu(self):
        menu = Gtk.MenuButton(icon_name='open-menu-symbolic', tooltip_text='Settings')
        popover = Gtk.Popover()
        preferences = Adw.PreferencesGroup()
        preferences.set_margin_top(8)
        preferences.set_margin_bottom(8)
        preferences.set_margin_start(8)
        preferences.set_margin_end(8)

        for key, title in (
            ('show_temp_graph', 'Show temperature graph'),
            ('show_rpm_graph', 'Show fan RPM graph'),
            ('use_nvidia', 'Read GPU temperature from NVIDIA when the GPU is awake'),
            ('restore_on_exit', 'Restore automatic control on exit'),
        ):
            row = Adw.SwitchRow(title=title, active=self.settings[key])
            row.connect('notify::active', self.on_setting_changed, key)
            preferences.add(row)

        popover.set_child(preferences)
        menu.set_popover(popover)
        return menu

    def on_setting_changed(self, row, _property, key):
        self.settings[key] = row.get_active()
        self.temp_card.set_visible(self.settings['show_temp_graph'])
        self.rpm_card.set_visible(self.settings['show_rpm_graph'])
        if key == 'use_nvidia':
            self.update_sensors()
        save_settings(self.settings)

    def run_helper(self, *args):
        if self.closing:
            return
        if HELPER != INSTALLED_HELPER:
            self.show_helper_result(NOT_INSTALLED)
            return
        self.commands.submit(args, lambda result: GLib.idle_add(self.show_helper_result, result))

    def show_helper_result(self, message):
        if message is not None:
            self.helper_banner.set_title(message)
        self.helper_banner.set_revealed(message is not None)

    def on_window_close(self, _window):
        self.begin_shutdown()
        return True

    def on_exit_signal(self):
        self.begin_shutdown()
        return GLib.SOURCE_CONTINUE

    def begin_shutdown(self):
        if self.closing:
            return
        self.closing = True
        self.slider_debounce.cancel()
        if self.settings['restore_on_exit'] and self.settings['last_mode'] == 'manual':
            # Slider speeds are undone on exit, so the laptop is back on automatic control.
            self.settings['last_mode'] = 'auto'
            save_settings(self.settings)
        self.win.set_sensitive(False)
        self.commands.close(self.settings['restore_on_exit'], lambda: GLib.idle_add(self.quit))

    def show_mode(self, key):
        """Highlight the preset button for key ('manual' highlights none) and set the badge."""
        for k, b in self.preset_btns.items():
            if k == key:
                b.add_css_class('suggested-action')
            else:
                b.remove_css_class('suggested-action')
        self.mode_badge.set_label('Manual' if key == 'manual' else PRESETS[key][3])
        self.manual_mode = key == 'manual'

    def set_sliders_quietly(self, cpu, gpu):
        """Move the sliders without triggering their handlers (no fan commands)."""
        for side, slider, value in (('cpu', self.cpu_slider, cpu), ('gpu', self.gpu_slider, gpu)):
            handler = self.slider_handlers[side]
            slider.handler_block(handler)
            try:
                slider.set_value(value)
            finally:
                slider.handler_unblock(handler)

    def remember_mode(self, key):
        self.settings['last_mode'] = key
        save_settings(self.settings)

    def restore_saved_mode(self):
        """Show the mode chosen last time and re-apply it, so the window matches the laptop
        (the laptop may have reset after a reboot or after the previous session's exit)."""
        key = self.settings['last_mode']
        if key == 'manual':
            cpu, gpu = self.settings['manual_cpu'], self.settings['manual_gpu']
            self.show_mode('manual')
            self.set_sliders_quietly(cpu, gpu)
            self.run_helper('cpu', str(cpu))
            self.run_helper('gpu', str(gpu))
        elif key != 'auto':
            self.apply_preset(key)
        else:
            self.show_mode('auto')

    def on_slider_changed(self, slider, side):
        self.show_mode('manual')
        self.slider_debounce.change(side, int(slider.get_value()))

    def send_manual_speed(self, side, speed):
        self.settings['manual_cpu'] = int(self.cpu_slider.get_value())
        self.settings['manual_gpu'] = int(self.gpu_slider.get_value())
        self.remember_mode('manual')
        self.run_helper(side, speed)

    def on_preset(self, btn, key):
        self.slider_debounce.cancel()
        self.apply_preset(key)
        self.remember_mode(key)

    def apply_preset(self, key):
        cv, gv, profile, _label = PRESETS[key]
        self.show_mode(key)
        self.run_helper('profile', profile)
        if cv is not None:
            self.set_sliders_quietly(cv, gv)
            self.run_helper('both', str(cv), str(gv))

    def update_badge(self, badge, temp):
        badge.remove_css_class('success')
        badge.remove_css_class('warning')
        badge.remove_css_class('error')
        if temp < 70:   badge.add_css_class('success')
        elif temp < 85: badge.add_css_class('warning')
        else:           badge.add_css_class('error')
        badge.set_label(f'{temp}°C')

    def update_sensors(self):
        cpu_rpm  = get_fan_rpm(1)
        gpu_rpm  = get_fan_rpm(2)
        cpu_temp = get_cpu_temp()
        gpu_temp = get_gpu_temp(use_nvidia=self.settings['use_nvidia'])

        if self.manual_mode:
            cpu_pct = int(self.cpu_slider.get_value())
            gpu_pct = int(self.gpu_slider.get_value())
        else:
            cpu_pct = min(100, int(cpu_rpm / MAX_RPM * 100))
            gpu_pct = min(100, int(gpu_rpm / MAX_RPM * 100))
            if self.settings['last_mode'] == 'auto':
                # The laptop controls the fans: let the sliders show the real speed.
                self.set_sliders_quietly(cpu_pct, gpu_pct)

        self.cpu_gauge.set_value(cpu_pct, cpu_rpm)
        self.gpu_gauge.set_value(gpu_pct, gpu_rpm)
        self.update_badge(self.cpu_badge, cpu_temp)
        self.update_badge(self.gpu_badge, gpu_temp)
        self.gpu_badge.set_tooltip_text('GPU sleeping' if get_gpu_state() == 'sleeping' else None)

        self.stat_labels['cpu_rpm'].set_label(f'{cpu_rpm:,}')
        self.stat_labels['gpu_rpm'].set_label(f'{gpu_rpm:,}')
        self.stat_labels['cpu_temp'].set_label(f'{cpu_temp}°C')
        self.stat_labels['gpu_temp'].set_label(f'{gpu_temp}°C')
        self.temp_graph.push(cpu_temp, gpu_temp)
        self.rpm_graph.push(cpu_rpm, gpu_rpm)
        return True

if __name__ == '__main__':
    raise SystemExit(FanApp().run())
