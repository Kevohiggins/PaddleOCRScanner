import wx
import os
import json
import logging
import threading
from config import CONFIG_FILE, DEFAULT_CONFIG, save_config

logger = logging.getLogger(__name__)

class HotkeyCaptureDialog(wx.Dialog):
    def __init__(self, parent, config, key_id):
        super().__init__(parent, title="Capturar Atajo", size=(350, 180))
        self.config = config; self.key_id = key_id; self.final_hotkey = ""
        panel = wx.Panel(self); sizer = wx.BoxSizer(wx.VERTICAL)
        self.label = wx.StaticText(panel, label="Presioná el atajo de teclas deseado.\nUsá R para restaurar al atajo por defecto, o Suprimir para borrarlo.", style=wx.ALIGN_CENTER)
        sizer.Add(self.label, 1, wx.EXPAND | wx.ALL, 20)
        panel.SetSizer(sizer)
        self.Bind(wx.EVT_CHAR_HOOK, self.on_key_down)

    def on_key_down(self, event):
        vk = event.GetKeyCode(); mods = []
        if event.ControlDown(): mods.append("ctrl")
        if event.AltDown(): mods.append("alt")
        if event.ShiftDown(): mods.append("shift")
        
        # R para resetear al valor por defecto (sin modificadores)
        if vk == ord('R') and not mods:
            self.final_hotkey = DEFAULT_CONFIG["global"].get(self.key_id, "")
            self.EndModal(wx.ID_OK)
            return
            
        # Suprimir para desasignar (sin modificadores)
        if vk == wx.WXK_DELETE and not mods:
            self.final_hotkey = "Sin asignar"
            self.EndModal(wx.ID_OK)
            return
        
        key = ""
        if 32 <= vk <= 126: key = chr(vk).lower()
        elif vk == wx.WXK_UP: key = "up"
        elif vk == wx.WXK_DOWN: key = "down"
        elif vk == wx.WXK_LEFT: key = "left"
        elif vk == wx.WXK_RIGHT: key = "right"
        elif vk == wx.WXK_RETURN: key = "enter"
        elif vk == wx.WXK_ESCAPE: key = "esc"
        elif vk == wx.WXK_SPACE: key = "space"
        elif vk == wx.WXK_TAB: key = "tab"
        elif vk == wx.WXK_BACK: key = "backspace"
        elif wx.WXK_F1 <= vk <= wx.WXK_F12: key = f"f{vk - wx.WXK_F1 + 1}"
        elif vk == wx.WXK_WINDOWS_MENU: key = "apps"
        elif vk == wx.WXK_HOME: key = "home"
        elif vk == wx.WXK_END: key = "end"
        elif vk == wx.WXK_PAGEUP: key = "page up"
        elif vk == wx.WXK_PAGEDOWN: key = "page down"
        elif vk == wx.WXK_INSERT: key = "insert"
        elif vk == wx.WXK_DELETE: key = "delete"

        if key:
            self.final_hotkey = "+".join(mods + [key]) if mods else key
            self.EndModal(wx.ID_OK)
        elif not mods: event.Skip()

class ConfigWindow(wx.Dialog):
    PRO_NAMES = {
        "hotkey_screen": "Escanear Pantalla", "hotkey_window": "Escanear Ventana", 
        "hotkey_config": "Abrir Configuración", "hotkey_quit": "Salir del Programa",
        "hotkey_dynamic": "Alternar Escaneo Dinámico", "hotkey_shadow_learn": "Aprender Sombras",
        "hotkey_shadow_clear": "Borrar Sombras", "hotkey_shadow_toggle": "Activar/Desactivar Sombras",
        "key_prev": "Resultado Anterior",
        "key_word_prev": "Palabra Anterior",
        "key_word_next": "Palabra Siguiente",
        "key_next": "Resultado Siguiente",
        "key_click": "Click Izquierdo", "key_double": "Doble Click",
        "key_right": "Click Derecho", "key_exit": "Salir de Navegación",
        "key_copy": "Copiar Resultado", "key_first": "Primer Resultado",
        "key_last": "Último Resultado", "key_repeat": "Repetir/Deletrear",
        "hotkey_manual": "Abrir Manual", "hotkey_toggle_auto_rescan": "Alternar Reescaneo",
        "hotkey_pdf": "Transcriptor/Traductor de Documentos"
    }

    def __init__(self, parent, full_config, current_profile="Global", active_app=""):
        super().__init__(parent, title="Configuración de PaddleOCR Scanner", size=(650, 600))
        self.full_config = full_config
        self.current_profile = current_profile
        self.active_app = active_app
        self.temp_config = full_config["profiles"].get(current_profile, full_config["global"]).copy()
        self.is_delete_mode = False
        
        from translator import translator_instance
        langs = translator_instance.get_available_languages_dict()
        self.trans_codes = sorted(langs.keys(), key=lambda k: langs[k])
        self.trans_names = [f"{langs[k]} ({k})" for k in self.trans_codes]
        
        main_sizer = wx.BoxSizer(wx.VERTICAL)
        
        # Selector de Perfil
        p_sizer = wx.BoxSizer(wx.HORIZONTAL)
        p_sizer.Add(wx.StaticText(self, label="Perfil Activo:"), 0, wx.CENTER | wx.ALL, 5)
        profiles = ["Global"] + list(full_config.get("profiles", {}).keys())
        self.profile_choice = wx.Choice(self, choices=profiles, name="Perfil Activo")
        try:
            self.profile_choice.SetSelection(profiles.index(self.current_profile))
        except:
            self.profile_choice.SetSelection(0)
            
        self.profile_choice.Bind(wx.EVT_CHOICE, self.on_profile_change)
        p_sizer.Add(self.profile_choice, 1, wx.EXPAND | wx.ALL, 5)
        
        self.btn_add = wx.Button(self, label="Añadir Perfil"); self.btn_add.Bind(wx.EVT_BUTTON, self.on_add_profile)
        self.btn_del = wx.Button(self, label="Eliminar Perfil"); self.btn_del.Bind(wx.EVT_BUTTON, self.on_del_profile)
        p_sizer.Add(self.btn_add, 0, wx.ALL, 5); p_sizer.Add(self.btn_del, 0, wx.ALL, 5)
        main_sizer.Add(p_sizer, 0, wx.EXPAND | wx.ALL, 10)

        # Tabs
        self.tabs = wx.Notebook(self)
        self.tab_general = wx.Panel(self.tabs); self.tab_keys = wx.ScrolledWindow(self.tabs, style=wx.VSCROLL)
        self.tab_ocr = wx.ScrolledWindow(self.tabs, style=wx.VSCROLL); self.tab_dynamic = wx.Panel(self.tabs)
        self.tab_trans = wx.Panel(self.tabs)
        self.tab_improvements = wx.Panel(self.tabs)
        self.tab_crops = wx.Panel(self.tabs) # Nueva pestaña para recortes
        
        self.tab_keys.SetScrollRate(0, 20); self.tab_ocr.SetScrollRate(0, 20)
        
        self.tabs.AddPage(self.tab_general, "General")
        self.tabs.AddPage(self.tab_keys, "Atajos de Teclado")
        self.tabs.AddPage(self.tab_ocr, "Precisión")
        self.tabs.AddPage(self.tab_improvements, "Mejoras para OCR")
        self.tabs.AddPage(self.tab_crops, "Recortes")
        self.tabs.AddPage(self.tab_dynamic, "Escaneo Dinámico")
        self.tabs.AddPage(self.tab_trans, "Traducción")
        
        self._setup_general_tab()
        self._setup_keys_tab()
        self._setup_ocr_tab()
        self._setup_improvements_tab()
        self._setup_crops_tab() # Nuevo
        self._setup_dynamic_tab()
        self._setup_trans_tab()
        
        main_sizer.Add(self.tabs, 1, wx.EXPAND | wx.ALL, 10)
        self.tabs.Bind(wx.EVT_NOTEBOOK_PAGE_CHANGED, self.on_tab_changed)
        
        # Botones Finales
        bottom_sizer = wx.BoxSizer(wx.HORIZONTAL)
        reset_btn = wx.Button(self, label="Restablecer Atajos")
        reset_btn.Bind(wx.EVT_BUTTON, self.on_reset_hotkeys)
        bottom_sizer.Add(reset_btn, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 10)
        bottom_sizer.AddStretchSpacer()

        btn_sizer = wx.StdDialogButtonSizer()
        save_btn = wx.Button(self, wx.ID_OK, label="Guardar"); save_btn.SetDefault()
        btn_sizer.AddButton(save_btn); btn_sizer.AddButton(wx.Button(self, wx.ID_CANCEL, label="Cancelar"))
        btn_sizer.Realize()
        bottom_sizer.Add(btn_sizer, 0, wx.ALIGN_CENTER_VERTICAL)
        main_sizer.Add(bottom_sizer, 0, wx.EXPAND | wx.ALL, 10)
        
        self.SetSizer(main_sizer); self.update_ui_from_config()
        self.Bind(wx.EVT_BUTTON, self.on_save, id=wx.ID_OK)

    def on_reset_hotkeys(self, event):
        if wx.MessageBox("¿Restablecer todos los atajos a sus valores por defecto?", "Confirmar", wx.YES_NO | wx.ICON_QUESTION, self) != wx.YES:
            return
        from config import DEFAULT_CONFIG
        for k, ctrl in self.hotkey_controls.items():
            if k in DEFAULT_CONFIG:
                ctrl.SetValue(DEFAULT_CONFIG[k])

    def on_tab_changed(self, event):
        if self.tabs.GetPageText(event.GetSelection()) == "Traducción":
            from translator import translator_instance
            if not translator_instance._initialized and not translator_instance._initializing:
                translator_instance.ensure_initialized()
                def safe_update():
                    try:
                        if self and bool(self): self.update_trans_ui()
                    except RuntimeError:
                        pass
                wx.CallLater(2000, safe_update)
        event.Skip()
        
        self.Raise()
        self.SetFocus()

    def _setup_general_tab(self):
        sizer = wx.BoxSizer(wx.VERTICAL); grid = wx.FlexGridSizer(cols=2, vgap=20, hgap=10); grid.AddGrowableCol(1)
        grid.Add(wx.StaticText(self.tab_general, label="Idioma OCR:"), 0, wx.ALIGN_CENTER_VERTICAL)
        langs = ["Latino", "Chino/Japonés", "Coreano", "Cirílico", "Tailandés", "Árabe", "Hindi"]
        self.lang_choice = wx.Choice(self.tab_general, choices=langs, name="Idioma OCR")
        grid.Add(self.lang_choice, 1, wx.EXPAND)
        grid.Add(wx.StaticText(self.tab_general, label="Dispositivo OpenVINO:"), 0, wx.ALIGN_CENTER_VERTICAL)
        self.device_choice = wx.Choice(self.tab_general, choices=["Solo CPU", "Solo GPU (Integrada)", "Automático (AUTO)"], name="Dispositivo OpenVINO")
        grid.Add(self.device_choice, 1, wx.EXPAND)
        
        self.auto_update_cb = wx.CheckBox(self.tab_general, label="Buscar actualizaciones automáticamente al iniciar", name="Buscar Actualizaciones")
        
        sizer.Add(grid, 0, wx.EXPAND | wx.ALL, 20)
        sizer.Add(self.auto_update_cb, 0, wx.ALL, 20)
        self.tab_general.SetSizer(sizer)

    def _add_spin(self, parent, sizer, label, min_v, max_v, name=""):
        sizer.Add(wx.StaticText(parent, label=label), 0, wx.ALIGN_CENTER_VERTICAL)
        spin = wx.SpinCtrl(parent, min=min_v, max=max_v, name=name or label)
        sizer.Add(spin, 1, wx.EXPAND); return spin

    def _setup_keys_tab(self):
        self.key_sizer = wx.BoxSizer(wx.VERTICAL)
        ids = ["hotkey_screen", "hotkey_window", "hotkey_config", "hotkey_quit", "hotkey_dynamic", 
               "hotkey_shadow_learn", "hotkey_shadow_clear", "hotkey_shadow_toggle",
               "key_first", "key_prev", "key_word_prev", "key_word_next", "key_next", "key_last", 
               "key_copy", "key_repeat", "key_click", "key_double", "key_right", "key_exit",
               "hotkey_manual", "hotkey_toggle_auto_rescan", "hotkey_pdf"]
        for kid in ids:
            btn = wx.Button(self.tab_keys, label=f"{self.PRO_NAMES[kid]}: ...", name=kid)
            btn.Bind(wx.EVT_BUTTON, self.on_capture)
            setattr(self, f"btn_{kid}", btn); self.key_sizer.Add(btn, 0, wx.EXPAND | wx.ALL, 5)
        self.tab_keys.SetSizer(self.key_sizer)

    def _setup_ocr_tab(self):
        sizer = wx.BoxSizer(wx.VERTICAL); grid = wx.FlexGridSizer(cols=2, vgap=15, hgap=10); grid.AddGrowableCol(1)
        self.min_conf = self._add_spin(self.tab_ocr, grid, "Confianza mínima (1-100%):", 1, 100)
        self.row_tol = self._add_spin(self.tab_ocr, grid, "Agrupar filas (Tolerancia en px):", 1, 200)
        self.shadow_burst = self._add_spin(self.tab_ocr, grid, "Fotos para aprendizaje del modo sombra (2-15):", 2, 15)
        grid.Add(wx.StaticText(self.tab_ocr, label="Escala de imagen:"), 0, wx.ALIGN_CENTER_VERTICAL)
        self.scale_choice = wx.Choice(self.tab_ocr, choices=[
            "Baja: Muy rápida (40%)", "Media-Baja: Rápida y fluida (50%)", "Media: Equilibrada (60%)",
            "Media-Alta: Rápida y precisa (75%)", "Alta: Precisión mejorada (90%)",
            "Nativa: Normal (100%)", "Muy Alta: Para pantallas de alta densidad (150%)",
            "Ultra: Para fuentes minúsculas (200%)"
        ], name="Escala de imagen")
        grid.Add(self.scale_choice, 1, wx.EXPAND)
        
        grid.Add(wx.StaticText(self.tab_ocr, label="Reescanear tras click:"), 0, wx.ALIGN_CENTER_VERTICAL)
        self.auto_rescan = wx.CheckBox(self.tab_ocr, label="Activar reescaneo automático")
        grid.Add(self.auto_rescan, 1, wx.EXPAND)
        self.auto_rescan_periodic = wx.CheckBox(self.tab_ocr, label="Reescaneo periódico en navegación (solo si cambia la pantalla)")
        grid.Add(self.auto_rescan_periodic, 1, wx.EXPAND)
        
        self.auto_rescan_delay = self._add_spin(self.tab_ocr, grid, "Espera para reescaneo (décimas):", 1, 100)
        self.auto_rescan_interval = self._add_spin(self.tab_ocr, grid, "Intervalo reescaneo periódico (seg):", 1, 60)
        
        sizer.Add(grid, 1, wx.EXPAND | wx.ALL, 20)
        self.tab_ocr.SetSizer(sizer)

    def _setup_crops_tab(self):
        sizer = wx.BoxSizer(wx.VERTICAL); grid = wx.FlexGridSizer(cols=2, vgap=15, hgap=10); grid.AddGrowableCol(1)
        self.crop_t = self._add_spin(self.tab_crops, grid, "Recorte Superior (%):", 0, 100)
        self.crop_b = self._add_spin(self.tab_crops, grid, "Recorte Inferior (%):", 0, 100)
        self.crop_l = self._add_spin(self.tab_crops, grid, "Recorte Izquierdo (%):", 0, 100)
        self.crop_r = self._add_spin(self.tab_crops, grid, "Recorte Derecho (%):", 0, 100)
        
        sizer.Add(grid, 1, wx.EXPAND | wx.ALL, 20)
        self.tab_crops.SetSizer(sizer)

    def _setup_improvements_tab(self):
        sizer = wx.BoxSizer(wx.VERTICAL)
        grid = wx.FlexGridSizer(cols=2, vgap=15, hgap=10)
        grid.AddGrowableCol(1)
        
        grid.Add(wx.StaticText(self.tab_improvements, label="Enfoque de Bordes:"), 0, wx.ALIGN_CENTER_VERTICAL)
        self.use_sharpening = wx.CheckBox(self.tab_improvements, label="Activar Enfoque (Mejora letras borrosas)")
        grid.Add(self.use_sharpening, 1, wx.EXPAND)
        
        grid.Add(wx.StaticText(self.tab_improvements, label="Contraste Adaptativo:"), 0, wx.ALIGN_CENTER_VERTICAL)
        self.use_clahe = wx.CheckBox(self.tab_improvements, label="Activar CLAHE (Útil para juegos oscuros)")
        grid.Add(self.use_clahe, 1, wx.EXPAND)
        
        grid.Add(wx.StaticText(self.tab_improvements, label="Binarización:"), 0, wx.ALIGN_CENTER_VERTICAL)
        self.use_binarization = wx.CheckBox(self.tab_improvements, label="Activar Blanco y Negro puro")
        grid.Add(self.use_binarization, 1, wx.EXPAND)
        
        grid.Add(wx.StaticText(self.tab_improvements, label="Engrosar Letras:"), 0, wx.ALIGN_CENTER_VERTICAL)
        self.use_dilation = wx.CheckBox(self.tab_improvements, label="Activar Dilatación (Para fuentes muy finas)")
        grid.Add(self.use_dilation, 1, wx.EXPAND)
        
        sizer.Add(grid, 1, wx.EXPAND | wx.ALL, 20)
        self.tab_improvements.SetSizer(sizer)

    def _setup_dynamic_tab(self):
        sizer = wx.BoxSizer(wx.VERTICAL); grid = wx.FlexGridSizer(cols=2, vgap=20, hgap=10); grid.AddGrowableCol(1)
        self.dyn_target = wx.RadioBox(self.tab_dynamic, label="Objetivo del escaneo", choices=["Pantalla Completa", "Ventana Activa"], name="Objetivo")
        sizer.Add(self.dyn_target, 0, wx.EXPAND | wx.ALL, 10)
        self.dyn_interval = self._add_spin(self.tab_dynamic, grid, "Intervalo de escaneo (décimas):", 1, 100, name="Intervalo")
        grid.Add(wx.StaticText(self.tab_dynamic, label="Sensibilidad al cambio:"), 0, wx.ALIGN_CENTER_VERTICAL)
        self.dyn_sens = wx.Choice(self.tab_dynamic, choices=[
            "Nivel 1 (Mínima)", "Nivel 2", "Nivel 3", "Nivel 4",
            "Nivel 5 (Medio)", "Nivel 6", "Nivel 7", "Nivel 8",
            "Nivel 9", "Nivel 10 (Máxima)"
        ], name="Sensibilidad")
        grid.Add(self.dyn_sens, 1, wx.EXPAND)
        sizer.Add(grid, 1, wx.EXPAND | wx.ALL, 20)
        self.dyn_diff = wx.CheckBox(self.tab_dynamic, label="Modo Diferencial: solo leer texto nuevo (ideal para chats y subtítulos)")
        sizer.Add(self.dyn_diff, 0, wx.ALL, 15)
        self.dyn_interrupt = wx.CheckBox(self.tab_dynamic, label="Interrumpir lector de pantalla para leer resultados nuevos")
        sizer.Add(self.dyn_interrupt, 0, wx.ALL, 15)
        self.tab_dynamic.SetSizer(sizer)

    def _setup_trans_tab(self):
        sizer = wx.BoxSizer(wx.VERTICAL); grid = wx.FlexGridSizer(cols=2, vgap=20, hgap=10); grid.AddGrowableCol(1)
        
        grid.Add(wx.StaticText(self.tab_trans, label="Tipo de traducción:"), 0, wx.ALIGN_CENTER_VERTICAL)
        self.trans_type = wx.Choice(self.tab_trans, choices=[
            "Desactivada", "Local (Offline)", "Online (Translators)"
        ], name="Tipo de traducción")
        self.trans_type.Bind(wx.EVT_CHOICE, self.update_trans_ui)
        grid.Add(self.trans_type, 1, wx.EXPAND)
        
        # Nuevo: Servicio Online
        self.lbl_service = wx.StaticText(self.tab_trans, label="Servicio Online:")
        grid.Add(self.lbl_service, 0, wx.ALIGN_CENTER_VERTICAL)
        self.trans_service = wx.Choice(self.tab_trans, choices=[
            "google", "bing", "deepl", "yandex", "baidu", "alibaba", 
            "apertium", "caiyun", "cloudTranslation", "elia", "hujiang", 
            "iciba", "iflytek", "itranslate", "lingvanex", "myMemory", 
            "niutrans", "papago", "qqFanyi", "reverso", "sogou", 
            "sysTran", "translateCom", "translateMe", "volcEngine", 
            "youdao"
        ], name="Servicio Online")
        grid.Add(self.trans_service, 1, wx.EXPAND)
        
        grid.Add(wx.StaticText(self.tab_trans, label="Traducir de (Origen):"), 0, wx.ALIGN_CENTER_VERTICAL)
        self.trans_from = wx.Choice(self.tab_trans, choices=self.trans_names, name="Traducir de")
        self.trans_from.Bind(wx.EVT_CHOICE, self.update_trans_ui)
        grid.Add(self.trans_from, 1, wx.EXPAND)

        grid.Add(wx.StaticText(self.tab_trans, label="Traducir a (Destino):"), 0, wx.ALIGN_CENTER_VERTICAL)
        self.trans_to = wx.Choice(self.tab_trans, choices=self.trans_names, name="Traducir a")
        self.trans_to.Bind(wx.EVT_CHOICE, self.update_trans_ui)
        grid.Add(self.trans_to, 1, wx.EXPAND)
        
        sizer.Add(grid, 0, wx.EXPAND | wx.ALL, 15)
        
        # Nuevo: Intercambio Inteligente
        self.trans_swap = wx.CheckBox(self.tab_trans, label="Intercambio Inteligente (Detectar idioma y traducir al opuesto)")
        sizer.Add(self.trans_swap, 0, wx.ALL, 15)
        
        # Nuevo: Paralelización
        para_sizer = wx.BoxSizer(wx.HORIZONTAL)
        para_sizer.Add(wx.StaticText(self.tab_trans, label="Páginas a traducir en paralelo (Transcriptor):"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 10)
        self.trans_parallel = wx.SpinCtrl(self.tab_trans, min=1, max=30)
        para_sizer.Add(self.trans_parallel, 0, wx.EXPAND)
        sizer.Add(para_sizer, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 15)

        # Nuevo: Paralelización de extracción OCR
        ocr_para_sizer = wx.BoxSizer(wx.HORIZONTAL)
        ocr_para_sizer.Add(wx.StaticText(self.tab_trans, label="Páginas a extraer en paralelo (OCR):"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 10)
        self.ocr_parallel = wx.SpinCtrl(self.tab_trans, min=1, max=30)
        ocr_para_sizer.Add(self.ocr_parallel, 0, wx.EXPAND)
        sizer.Add(ocr_para_sizer, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 15)
        
        self.trans_status = wx.StaticText(self.tab_trans, label="Estado: Listo")
        sizer.Add(self.trans_status, 0, wx.LEFT, 15)
        self.trans_prog = wx.Gauge(self.tab_trans, range=100); sizer.Add(self.trans_prog, 0, wx.EXPAND | wx.ALL, 15)
        self.btn_download = wx.Button(self.tab_trans, label="Descargar Modelo"); self.btn_download.Bind(wx.EVT_BUTTON, self.on_trans_action)
        sizer.Add(self.btn_download, 0, wx.ALIGN_CENTER | wx.ALL, 10)
        self.tab_trans.SetSizer(sizer)

    def update_trans_ui(self, event=None):
        from translator import translator_instance
        
        selection = self.trans_type.GetSelection()
        enabled = (selection != 0)
        is_local = (selection == 1)
        is_online = (selection == 2)
        
        self.trans_from.Enable(enabled)
        self.trans_to.Enable(enabled)
        
        # Ocultar/Mostrar controles específicos de Offline (Local)
        self.btn_download.Show(is_local)
        self.trans_status.Show(is_local)
        self.trans_prog.Show(is_local)
        
        # Nuevo: Ocultar/Mostrar controles específicos de Online
        self.lbl_service.Show(is_online)
        self.trans_service.Show(is_online)
        self.trans_swap.Show(is_online)
        
        # Guardar selección actual para intentar mantenerla
        current_from_code = "en"
        current_to_code = "es"
        if hasattr(self, 'current_trans_codes') and self.trans_from.GetSelection() != wx.NOT_FOUND:
            try:
                current_from_code = self.current_trans_codes[self.trans_from.GetSelection()]
                current_to_code = self.current_trans_codes[self.trans_to.GetSelection()]
            except: pass
            
        # Usamos siempre la lista de idiomas Offline (estática) para simplificar
        # y remover la dependencia de deep_translator.
        self.current_trans_names = self.trans_names
        self.current_trans_codes = self.trans_codes
        
        self.trans_from.Clear()
        self.trans_from.AppendItems(self.trans_names)
        self.trans_to.Clear()
        self.trans_to.AppendItems(self.trans_names)
        
        if current_from_code in self.trans_codes: self.trans_from.SetSelection(self.trans_codes.index(current_from_code))
        if current_to_code in self.trans_codes: self.trans_to.SetSelection(self.trans_codes.index(current_to_code))
        
        if is_local:
            f = self.trans_codes[self.trans_from.GetSelection()]
            t = self.trans_codes[self.trans_to.GetSelection()]
            if translator_instance.is_model_installed(f, t):
                self.btn_download.SetLabel(f"Eliminar Modelo {f} -> {t}")
                self.btn_download.SetForegroundColour(wx.RED)
                self.is_delete_mode = True
            else:
                self.btn_download.SetLabel(f"Descargar Modelo {f} -> {t}")
                self.btn_download.SetForegroundColour(wx.NullColour)
                self.is_delete_mode = False
                
        self.tab_trans.Layout()

    def on_trans_action(self, event):
        from translator import translator_instance
        f_code = self.trans_codes[self.trans_from.GetSelection()]
        t_code = self.trans_codes[self.trans_to.GetSelection()]
        if self.is_delete_mode:
            if wx.MessageBox(f"¿Eliminar modelo {f_code} -> {t_code}?", "Confirmar", wx.YES_NO) == wx.YES:
                if translator_instance.delete_model(f_code, t_code): self.update_trans_ui()
        else:
            self.btn_download.Disable(); self.trans_status.SetLabel("Estado: Descargando...")
            def run():
                def up(msg, p): wx.CallAfter(self.trans_status.SetLabel, f"Estado: {msg}"); wx.CallAfter(self.trans_prog.SetValue, p)
                if translator_instance.download_model(f_code, t_code, up):
                    wx.CallAfter(self.on_download_complete)
                else:
                    wx.CallAfter(lambda: wx.MessageBox("Error en descarga.", "Error", parent=self))
                wx.CallAfter(self.btn_download.Enable); wx.CallAfter(self.update_trans_ui)
            threading.Thread(target=run, daemon=True).start()

    def on_download_complete(self):
        from translator import translator_instance
        translator_instance.refresh_languages()
        self.update_trans_ui()
        wx.MessageBox("Modelo descargado", "Éxito", parent=self)
        self.btn_download.SetFocus()

    def on_profile_change(self, event):
        new_p = self.profile_choice.GetStringSelection(); self._update_temp_config_from_ui()
        if self.current_profile == "Global": self.full_config["global"].update(self.temp_config)
        else: self.full_config["profiles"][self.current_profile] = self.temp_config.copy()
        self.current_profile = new_p
        self.temp_config = self.full_config["profiles"].get(new_p, self.full_config["global"]).copy()
        self.update_ui_from_config()

    def on_add_profile(self, event):
        dlg = wx.TextEntryDialog(self, f"Nombre del nuevo perfil (ej. {self.active_app if self.active_app else 'notepad.exe'}):", "Añadir Perfil", value=self.active_app)
        if dlg.ShowModal() == wx.ID_OK:
            name = dlg.GetValue().strip()
            if name and name not in self.full_config["profiles"]:
                self.full_config["profiles"][name] = self.full_config["global"].copy()
                self.profile_choice.Append(name); self.profile_choice.SetStringSelection(name); self.on_profile_change(None)

    def on_del_profile(self, event):
        p = self.profile_choice.GetStringSelection()
        if p != "Global" and wx.MessageBox(f"¿Eliminar perfil '{p}' y sus sombras asociadas?", "Confirmar", wx.YES_NO) == wx.YES:
            del self.full_config["profiles"][p]
            if "shadow_profiles" in self.full_config and p in self.full_config["shadow_profiles"]:
                del self.full_config["shadow_profiles"][p]
            self.profile_choice.Delete(self.profile_choice.GetSelection())
            self.current_profile = "Global"
            self.profile_choice.SetSelection(0)
            self.temp_config = self.full_config["global"].copy()
            self.update_ui_from_config()

    def on_capture(self, event):
        btn = event.GetEventObject(); kid = btn.GetName()
        dlg = HotkeyCaptureDialog(self, self.temp_config, kid)
        if dlg.ShowModal() == wx.ID_OK:
            self.temp_config[kid] = dlg.final_hotkey; btn.SetLabel(f"{self.PRO_NAMES[kid]}: {dlg.final_hotkey}")
        dlg.Destroy()

    def update_ui_from_config(self):
        c = self.temp_config; defs = DEFAULT_CONFIG["global"]
        l_map = {"latin":0, "chinese":1, "japanese":1, "korean":2, "cyrillic":3, "thai":4, "arabic":5, "hindi":6}
        self.lang_choice.SetSelection(l_map.get(c.get("ocr_language", "latin"), 0))
        device = c.get("openvino_device", "AUTO")
        if "openvino_device" not in c and "use_gpu" in c:
            device = "GPU" if c["use_gpu"] else "CPU"
        d_idx = 0
        if device == "GPU": d_idx = 1
        elif device == "AUTO": d_idx = 2
        self.device_choice.SetSelection(d_idx)
        self.auto_update_cb.SetValue(c.get("auto_check_updates", True))
        for kid in self.PRO_NAMES: getattr(self, f"btn_{kid}").SetLabel(f"{self.PRO_NAMES[kid]}: {c.get(kid, defs.get(kid, 'Sin asignar'))}")
        self.min_conf.SetValue(int(c.get("min_confidence", 0.5) * 100))
        s_vals = [0.4, 0.5, 0.6, 0.75, 0.9, 1.0, 1.5, 2.0]
        current_scale = float(c.get("image_scale", 0.5))
        s_idx = min(range(len(s_vals)), key=lambda i: abs(s_vals[i] - current_scale))
        self.scale_choice.SetSelection(s_idx)
        self.crop_t.SetValue(int(c.get("crop_top", 0))); self.crop_b.SetValue(int(c.get("crop_bottom", 0)))
        self.crop_l.SetValue(int(c.get("crop_left", 0))); self.crop_r.SetValue(int(c.get("crop_right", 0)))
        self.row_tol.SetValue(int(c.get("row_tolerance", 20)))
        self.shadow_burst.SetValue(int(c.get("shadow_burst_count", 4)))
        self.use_clahe.SetValue(c.get("use_clahe", False))
        self.use_sharpening.SetValue(c.get("use_sharpening", False))
        self.use_binarization.SetValue(c.get("use_binarization", False))
        self.use_dilation.SetValue(c.get("use_dilation", False))
        self.auto_rescan.SetValue(c.get("auto_rescan_after_click", False))
        self.auto_rescan_periodic.SetValue(c.get("auto_rescan_periodic", False))
        self.auto_rescan_delay.SetValue(int(c.get("auto_rescan_delay", 5)))
        self.auto_rescan_interval.SetValue(int(c.get("auto_rescan_interval", 3)))
        self.dyn_target.SetSelection(0 if c.get("dynamic_target", "screen") == "screen" else 1)
        self.dyn_interval.SetValue(int(c.get("dynamic_interval", 1.0) * 10))
        sens_val = int(c.get("dynamic_sensitivity", 50))
        s_idx = max(0, min(9, (sens_val // 10) - 1))
        self.dyn_sens.SetSelection(s_idx)
        self.dyn_diff.SetValue(c.get("dynamic_diff_mode", False))
        self.dyn_interrupt.SetValue(c.get("dynamic_interrupt", False))
        t_type = c.get("translate_type", "local" if c.get("translate_enabled", False) else "disabled")
        if t_type == "disabled": t_idx = 0
        elif t_type == "local": t_idx = 1
        else: t_idx = 2 # online
        self.trans_type.SetSelection(t_idx)
        f_code = c.get("translate_from", "en"); t_code = c.get("translate_to", "es")
        if f_code in self.trans_codes: self.trans_from.SetSelection(self.trans_codes.index(f_code))
        if t_code in self.trans_codes: self.trans_to.SetSelection(self.trans_codes.index(t_code))
        
        # Nuevo: Cargar servicio y swap
        service = c.get("translate_service", "google")
        self.trans_service.SetStringSelection(service)
        self.trans_swap.SetValue(c.get("translate_swap", False))
        self.trans_parallel.SetValue(int(c.get("translate_parallel_pages", 5)))
        self.ocr_parallel.SetValue(int(c.get("ocr_parallel_pages", 4)))
        
        self.update_trans_ui()

    def _update_temp_config_from_ui(self):
        l_codes = ["latin", "chinese", "korean", "cyrillic", "thai", "arabic", "hindi"]
        self.temp_config["ocr_language"] = l_codes[self.lang_choice.GetSelection()]
        d_map = {0: "CPU", 1: "GPU", 2: "AUTO"}
        self.temp_config["openvino_device"] = d_map.get(self.device_choice.GetSelection(), "AUTO")
        self.temp_config["auto_check_updates"] = self.auto_update_cb.GetValue()
        self.temp_config["min_confidence"] = self.min_conf.GetValue() / 100.0
        s_vals = [0.4, 0.5, 0.6, 0.75, 0.9, 1.0, 1.5, 2.0]; self.temp_config["image_scale"] = s_vals[self.scale_choice.GetSelection()]
        self.temp_config["crop_top"] = self.crop_t.GetValue(); self.temp_config["crop_bottom"] = self.crop_b.GetValue()
        self.temp_config["crop_left"] = self.crop_l.GetValue(); self.temp_config["crop_right"] = self.crop_r.GetValue()
        self.temp_config["row_tolerance"] = self.row_tol.GetValue()
        self.temp_config["shadow_burst_count"] = self.shadow_burst.GetValue()
        self.temp_config["use_clahe"] = self.use_clahe.GetValue()
        self.temp_config["use_sharpening"] = self.use_sharpening.GetValue()
        self.temp_config["use_binarization"] = self.use_binarization.GetValue()
        self.temp_config["use_dilation"] = self.use_dilation.GetValue()
        self.temp_config["auto_rescan_after_click"] = self.auto_rescan.GetValue()
        self.temp_config["auto_rescan_periodic"] = self.auto_rescan_periodic.GetValue()
        self.temp_config["auto_rescan_delay"] = self.auto_rescan_delay.GetValue()
        self.temp_config["auto_rescan_interval"] = self.auto_rescan_interval.GetValue()
        self.temp_config["dynamic_target"] = "screen" if self.dyn_target.GetSelection() == 0 else "window"
        self.temp_config["dynamic_interval"] = self.dyn_interval.GetValue() / 10.0
        s_vals = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]
        self.temp_config["dynamic_sensitivity"] = s_vals[self.dyn_sens.GetSelection()]
        self.temp_config["dynamic_diff_mode"] = self.dyn_diff.GetValue()
        self.temp_config["dynamic_interrupt"] = self.dyn_interrupt.GetValue()
        t_idx = self.trans_type.GetSelection()
        t_vals = ["disabled", "local", "online"]
        self.temp_config["translate_type"] = t_vals[t_idx]
        self.temp_config["translate_enabled"] = (t_idx != 0)
        codes = getattr(self, "current_trans_codes", self.trans_codes)
        self.temp_config["translate_from"] = codes[self.trans_from.GetSelection()]
        self.temp_config["translate_to"] = codes[self.trans_to.GetSelection()]
        self.temp_config["translate_service"] = self.trans_service.GetStringSelection()
        self.temp_config["translate_swap"] = self.trans_swap.GetValue()
        self.temp_config["translate_parallel_pages"] = self.trans_parallel.GetValue()
        self.temp_config["ocr_parallel_pages"] = self.ocr_parallel.GetValue()

    def on_save(self, event):
        self._update_temp_config_from_ui()
        if self.current_profile == "Global": self.full_config["global"].update(self.temp_config)
        else: self.full_config["profiles"][self.current_profile] = self.temp_config.copy()
        save_config(self.full_config); self.EndModal(wx.ID_OK)

def show_config_window(full_config, current_profile="Global", active_app=""):
    dlg = ConfigWindow(None, full_config, current_profile, active_app=active_app)
    dlg.Raise()
    dlg.SetFocus()
    if dlg.ShowModal() == wx.ID_OK: return dlg.full_config
    return None
