"""Shared visual tokens and CustomTkinter appearance settings."""

import customtkinter as ctk


MODE = "light"

COLOR = {
    "primary": "#0C3965",
    "primary_hover": "#092D50",
    "background": "#F3F6F9",
    "surface": "#FFFFFF",
    "border": "#DCE4EC",
    "text": "#172B3D",
    "muted": "#607487",
    "placeholder": "#7B8C9B",
    "icon_background": "#EDF2F7",
    "menu_hover": "#F7FAFC",
    "menu_pressed": "#EAF1F7",
    "error": "#B42318",
}

FONT_FAMILY = "Arial"
FONT_SIZE = {
    "company": 16,
    "title": 34,
    "description": 15,
    "section": 17,
    "field": 14,
    "button": 15,
    "menu_title": 28,
    "menu_item": 17,
    "menu_description": 13,
    "menu_icon": 25,
    "menu_status": 10,
    "user_name": 12,
    "user_icon": 14,
    "user_role": 10,
    "load_title": 23,
}

ELEMENT = {
    "card_width": 560,
    "card_padding_x": 48,
    "card_padding_y": 42,
    "field_height": 44,
    "button_height": 48,
    "corner_radius": 14,
    "field_radius": 8,
    "spacing": 16,
    "menu_outer_padding": 40,
    "menu_tile_height": 142,
    "menu_icon_size": 48,
    "menu_description_width": 320,
    "load_form_width": 700,
    "load_form_height": 500,
    "load_form_padding_x": 42,
    "load_form_padding_y": 8,
    "user_badge_width": 220,
    "user_badge_height": 40,
    "series_list_height": 84,
    "series_quantity_width": 104,
    "series_action_width": 32,
    "series_row_height": 30,
}


def apply() -> None:
    """Set the shared CustomTkinter appearance before creating widgets."""
    ctk.set_appearance_mode(MODE)
