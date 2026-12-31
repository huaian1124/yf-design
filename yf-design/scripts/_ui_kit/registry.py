"""yf-design v5.48.0: Shadcn Registry JSON & CSS Container Queries (@container) exporter."""
from __future__ import annotations

import html
from pathlib import Path
from typing import Any

from _common import write_json
import palette

from ._core import _THEME_TOGGLE_JS, _resolve_dual_theme, _shared_base_css

REGISTRY_SCHEMA_URL = "https://ui.shadcn.com/schema/registry.json"
REGISTRY_ITEM_SCHEMA_URL = "https://ui.shadcn.com/schema/registry-item.json"

DEFAULT_REGISTRY_COMPONENTS: tuple[str, ...] = (
    "button",
    "card",
    "badge",
    "input",
    "dialog",
    "metric-card",
)


def _hex_to_oklch_css(hex_str: str) -> str:
    """Convert a #RRGGBB color to CSS Color Level 4 oklch(L C H) syntax."""
    lightness, chroma, hue = palette.hex_to_oklch(hex_str)
    return f"oklch({lightness:.4f} {chroma:.4f} {hue:.2f})"


def _build_oklch_css_vars(bundle: dict[str, Any]) -> dict[str, dict[str, str]]:
    """Build Shadcn-compatible cssVars with theme, light, and dark OKLCH tokens."""
    fonts = bundle["fonts"]
    light_v = bundle["light_vars"]
    dark_v = bundle["dark_vars"]

    def _mode_map(mode_vars: dict[str, str]) -> dict[str, str]:
        return {
            "background": _hex_to_oklch_css(mode_vars["--bg"]),
            "foreground": _hex_to_oklch_css(mode_vars["--fg"]),
            "card": _hex_to_oklch_css(mode_vars["--surface"]),
            "card-foreground": _hex_to_oklch_css(mode_vars["--fg"]),
            "muted": _hex_to_oklch_css(mode_vars["--surface-alt"]),
            "muted-foreground": _hex_to_oklch_css(mode_vars["--fg-muted"]),
            "primary": _hex_to_oklch_css(mode_vars["--accent-btn-bg"]),
            "primary-foreground": _hex_to_oklch_css(mode_vars["--accent-btn-fg"]),
            "secondary": _hex_to_oklch_css(mode_vars["--accent-soft"]),
            "secondary-foreground": _hex_to_oklch_css(mode_vars["--accent-soft-fg"]),
            "accent": _hex_to_oklch_css(mode_vars["--accent"]),
            "accent-foreground": _hex_to_oklch_css(mode_vars["--accent-btn-fg"]),
            "border": _hex_to_oklch_css(mode_vars["--border"]),
            "input": _hex_to_oklch_css(mode_vars["--border-strong"]),
            "ring": _hex_to_oklch_css(mode_vars["--accent"]),
            "success": _hex_to_oklch_css(mode_vars["--pass-bg"]),
            "success-foreground": _hex_to_oklch_css(mode_vars["--pass-fg"]),
            "warning": _hex_to_oklch_css(mode_vars["--warn-bg"]),
            "warning-foreground": _hex_to_oklch_css(mode_vars["--warn-fg"]),
            "destructive": _hex_to_oklch_css(mode_vars["--fail-bg"]),
            "destructive-foreground": _hex_to_oklch_css(mode_vars["--fail-fg"]),
        }

    return {
        "theme": {
            "font-sans": fonts["sans"],
            "font-display": fonts["display"],
            "font-mono": "'JetBrains Mono', 'SFMono-Regular', Consolas, ui-monospace, monospace",
            "radius-sm": "6px",
            "radius-md": "10px",
            "radius-lg": "16px",
            "radius-pill": "999px",
            "container-narrow": "260px",
            "container-wide": "640px",
        },
        "light": _mode_map(light_v),
        "dark": _mode_map(dark_v),
    }


def _component_specs() -> dict[str, dict[str, Any]]:
    """Return metadata, accessible TSX source, and CSS (with @container) for all 6 components."""
    return {
        "button": {
            "title": "Button",
            "description": "Accessible button with primary, secondary, and outline variants plus 2px focus-visible ring.",
            "dependencies": [],
            "container_query": False,
            "tsx": (
                "import * as React from 'react';\n"
                "import './button.css';\n\n"
                "export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {\n"
                "  variant?: 'primary' | 'secondary' | 'outline';\n"
                "  size?: 'sm' | 'md' | 'lg';\n"
                "}\n\n"
                "export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(\n"
                "  ({ variant = 'primary', size = 'md', type = 'button', className = '', ...props }, ref) => (\n"
                "    <button\n"
                "      ref={ref}\n"
                "      type={type}\n"
                "      data-variant={variant}\n"
                "      data-size={size}\n"
                "      className={`yf-btn yf-btn--${variant} yf-btn--${size} ${className}`.trim()}\n"
                "      {...props}\n"
                "    />\n"
                "  )\n"
                ");\n"
                "Button.displayName = 'Button';\n"
            ),
            "css": (
                ".yf-btn {\n"
                "  display: inline-flex;\n"
                "  align-items: center;\n"
                "  justify-content: center;\n"
                "  gap: 0.5rem;\n"
                "  min-height: 40px;\n"
                "  min-width: 40px;\n"
                "  padding: 0 1rem;\n"
                "  border-radius: var(--radius-md, 10px);\n"
                "  border: 1px solid transparent;\n"
                "  font-family: inherit;\n"
                "  font-size: 0.9375rem;\n"
                "  font-weight: 600;\n"
                "  line-height: 1.2;\n"
                "  cursor: pointer;\n"
                "}\n"
                ".yf-btn--primary {\n"
                "  background: var(--primary);\n"
                "  color: var(--primary-foreground);\n"
                "}\n"
                ".yf-btn--secondary {\n"
                "  background: var(--secondary);\n"
                "  color: var(--secondary-foreground);\n"
                "  border-color: var(--border);\n"
                "}\n"
                ".yf-btn--outline {\n"
                "  background: transparent;\n"
                "  color: var(--foreground);\n"
                "  border-color: var(--input);\n"
                "}\n"
                ".yf-btn:focus-visible {\n"
                "  outline: 2px solid var(--ring);\n"
                "  outline-offset: 2px;\n"
                "}\n"
            ),
        },
        "badge": {
            "title": "Badge",
            "description": "High-contrast status badge supporting neutral, success, warning, and destructive tones.",
            "dependencies": [],
            "container_query": False,
            "tsx": (
                "import * as React from 'react';\n"
                "import './badge.css';\n\n"
                "export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {\n"
                "  tone?: 'neutral' | 'success' | 'warning' | 'destructive';\n"
                "}\n\n"
                "export function Badge({ tone = 'neutral', className = '', ...props }: BadgeProps) {\n"
                "  return (\n"
                "    <span\n"
                "      data-tone={tone}\n"
                "      className={`yf-badge yf-badge--${tone} ${className}`.trim()}\n"
                "      {...props}\n"
                "    />\n"
                "  );\n"
                "}\n"
            ),
            "css": (
                ".yf-badge {\n"
                "  display: inline-flex;\n"
                "  align-items: center;\n"
                "  gap: 0.25rem;\n"
                "  min-height: 24px;\n"
                "  padding: 0.125rem 0.625rem;\n"
                "  border-radius: var(--radius-pill, 999px);\n"
                "  font-size: 0.8125rem;\n"
                "  font-weight: 600;\n"
                "  line-height: 1.3;\n"
                "  border: 1px solid var(--border);\n"
                "}\n"
                ".yf-badge--neutral { background: var(--muted); color: var(--foreground); }\n"
                ".yf-badge--success { background: var(--success); color: var(--success-foreground); }\n"
                ".yf-badge--warning { background: var(--warning); color: var(--warning-foreground); }\n"
                ".yf-badge--destructive { background: var(--destructive); color: var(--destructive-foreground); }\n"
            ),
        },
        "input": {
            "title": "Input",
            "description": "Accessible text input with >=3.2:1 control border and clear 2px focus-visible indicator.",
            "dependencies": [],
            "container_query": False,
            "tsx": (
                "import * as React from 'react';\n"
                "import './input.css';\n\n"
                "export interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {\n"
                "  label?: string;\n"
                "}\n\n"
                "export const Input = React.forwardRef<HTMLInputElement, InputProps>(\n"
                "  ({ label, id, className = '', ...props }, ref) => (\n"
                "    <label className=\"yf-input-group\" htmlFor={id}>\n"
                "      {label ? <span className=\"yf-input-label\">{label}</span> : null}\n"
                "      <input\n"
                "        ref={ref}\n"
                "        id={id}\n"
                "        className={`yf-input ${className}`.trim()}\n"
                "        {...props}\n"
                "      />\n"
                "    </label>\n"
                "  )\n"
                ");\n"
                "Input.displayName = 'Input';\n"
            ),
            "css": (
                ".yf-input-group {\n"
                "  display: flex;\n"
                "  flex-direction: column;\n"
                "  gap: 0.375rem;\n"
                "}\n"
                ".yf-input-label {\n"
                "  font-size: 0.875rem;\n"
                "  font-weight: 600;\n"
                "  color: var(--foreground);\n"
                "}\n"
                ".yf-input {\n"
                "  min-height: 40px;\n"
                "  width: 100%;\n"
                "  padding: 0.5rem 0.75rem;\n"
                "  border-radius: var(--radius-md, 10px);\n"
                "  border: 1px solid var(--input);\n"
                "  background: var(--card);\n"
                "  color: var(--card-foreground);\n"
                "  font-family: inherit;\n"
                "  font-size: 0.9375rem;\n"
                "}\n"
                ".yf-input:focus-visible {\n"
                "  outline: 2px solid var(--ring);\n"
                "  outline-offset: 2px;\n"
                "}\n"
            ),
        },
        "card": {
            "title": "Card",
            "description": "Container-query adaptive card that switches from stacked to horizontal layout at 460px.",
            "dependencies": [],
            "container_query": True,
            "tsx": (
                "import * as React from 'react';\n"
                "import './card.css';\n\n"
                "export interface CardProps extends React.HTMLAttributes<HTMLElement> {\n"
                "  title: string;\n"
                "  eyebrow?: string;\n"
                "  footer?: React.ReactNode;\n"
                "}\n\n"
                "export function Card({ title, eyebrow, footer, children, className = '', ...props }: CardProps) {\n"
                "  return (\n"
                "    <div className=\"yf-card-container\">\n"
                "      <article className={`yf-card ${className}`.trim()} {...props}>\n"
                "        <div className=\"yf-card__body\">\n"
                "          {eyebrow ? <p className=\"yf-card__eyebrow\">{eyebrow}</p> : null}\n"
                "          <h3 className=\"yf-card__title\">{title}</h3>\n"
                "          <div className=\"yf-card__content\">{children}</div>\n"
                "        </div>\n"
                "        {footer ? <div className=\"yf-card__footer\">{footer}</div> : null}\n"
                "      </article>\n"
                "    </div>\n"
                "  );\n"
                "}\n"
            ),
            "css": (
                ".yf-card-container {\n"
                "  container-type: inline-size;\n"
                "  container-name: yf-card;\n"
                "  width: 100%;\n"
                "}\n"
                ".yf-card {\n"
                "  display: flex;\n"
                "  flex-direction: column;\n"
                "  gap: 0.75rem;\n"
                "  padding: 1rem;\n"
                "  border-radius: var(--radius-lg, 16px);\n"
                "  border: 1px solid var(--border);\n"
                "  background: var(--card);\n"
                "  color: var(--card-foreground);\n"
                "}\n"
                ".yf-card__eyebrow {\n"
                "  margin: 0;\n"
                "  font-size: 0.8125rem;\n"
                "  color: var(--muted-foreground);\n"
                "}\n"
                ".yf-card__title {\n"
                "  margin: 0;\n"
                "  font-size: 1.0625rem;\n"
                "  line-height: 1.3;\n"
                "}\n"
                ".yf-card__content {\n"
                "  font-size: 0.9375rem;\n"
                "  line-height: 1.5;\n"
                "}\n"
                ".yf-card__footer {\n"
                "  display: flex;\n"
                "  align-items: center;\n"
                "  gap: 0.5rem;\n"
                "  flex-wrap: wrap;\n"
                "}\n"
                "@container (min-width: 460px) {\n"
                "  .yf-card {\n"
                "    flex-direction: row;\n"
                "    align-items: center;\n"
                "    justify-content: space-between;\n"
                "    padding: 1.25rem 1.5rem;\n"
                "    gap: 1.25rem;\n"
                "  }\n"
                "  .yf-card__body {\n"
                "    flex: 1 1 auto;\n"
                "    min-width: 0;\n"
                "  }\n"
                "  .yf-card__footer {\n"
                "    flex: 0 0 auto;\n"
                "    justify-content: flex-end;\n"
                "  }\n"
                "}\n"
            ),
        },
        "metric-card": {
            "title": "Metric Card",
            "description": "Container-query KPI card that adapts value alignment and delta layout at 420px.",
            "dependencies": [],
            "container_query": True,
            "tsx": (
                "import * as React from 'react';\n"
                "import './metric-card.css';\n\n"
                "export interface MetricCardProps extends React.HTMLAttributes<HTMLElement> {\n"
                "  label: string;\n"
                "  value: string;\n"
                "  delta?: string;\n"
                "  context?: string;\n"
                "}\n\n"
                "export function MetricCard({ label, value, delta, context, className = '', ...props }: MetricCardProps) {\n"
                "  return (\n"
                "    <div className=\"yf-metric-container\">\n"
                "      <article className={`yf-metric ${className}`.trim()} {...props}>\n"
                "        <div className=\"yf-metric__head\">\n"
                "          <span className=\"yf-metric__label\">{label}</span>\n"
                "          {delta ? <span className=\"yf-metric__delta\">{delta}</span> : null}\n"
                "        </div>\n"
                "        <div className=\"yf-metric__value\">{value}</div>\n"
                "        {context ? <p className=\"yf-metric__context\">{context}</p> : null}\n"
                "      </article>\n"
                "    </div>\n"
                "  );\n"
                "}\n"
            ),
            "css": (
                ".yf-metric-container {\n"
                "  container-type: inline-size;\n"
                "  container-name: yf-metric;\n"
                "  width: 100%;\n"
                "}\n"
                ".yf-metric {\n"
                "  display: grid;\n"
                "  grid-template-columns: 1fr;\n"
                "  gap: 0.5rem;\n"
                "  padding: 1rem;\n"
                "  border-radius: var(--radius-lg, 16px);\n"
                "  border: 1px solid var(--border);\n"
                "  background: var(--card);\n"
                "  color: var(--card-foreground);\n"
                "}\n"
                ".yf-metric__head {\n"
                "  display: flex;\n"
                "  flex-wrap: wrap;\n"
                "  align-items: center;\n"
                "  justify-content: space-between;\n"
                "  gap: 0.375rem;\n"
                "}\n"
                ".yf-metric__label {\n"
                "  font-size: 0.875rem;\n"
                "  font-weight: 600;\n"
                "  color: var(--muted-foreground);\n"
                "}\n"
                ".yf-metric__delta {\n"
                "  display: inline-flex;\n"
                "  align-items: center;\n"
                "  padding: 0.125rem 0.5rem;\n"
                "  border-radius: var(--radius-pill, 999px);\n"
                "  background: var(--success);\n"
                "  color: var(--success-foreground);\n"
                "  font-size: 0.8125rem;\n"
                "  font-weight: 600;\n"
                "}\n"
                ".yf-metric__value {\n"
                "  font-family: var(--font-mono, monospace);\n"
                "  font-size: 1.75rem;\n"
                "  font-weight: 700;\n"
                "  line-height: 1.15;\n"
                "}\n"
                ".yf-metric__context {\n"
                "  margin: 0;\n"
                "  font-size: 0.875rem;\n"
                "  color: var(--muted-foreground);\n"
                "}\n"
                "@container (min-width: 420px) {\n"
                "  .yf-metric {\n"
                "    grid-template-columns: minmax(0, 1fr) auto;\n"
                "    align-items: center;\n"
                "    padding: 1.25rem 1.5rem;\n"
                "    column-gap: 1.25rem;\n"
                "  }\n"
                "  .yf-metric__head {\n"
                "    grid-column: 1;\n"
                "    justify-content: flex-start;\n"
                "  }\n"
                "  .yf-metric__context {\n"
                "    grid-column: 1;\n"
                "  }\n"
                "  .yf-metric__value {\n"
                "    grid-column: 2;\n"
                "    grid-row: 1 / span 2;\n"
                "    font-size: 2.25rem;\n"
                "    text-align: right;\n"
                "  }\n"
                "}\n"
            ),
        },
        "dialog": {
            "title": "Dialog",
            "description": "Accessible native dialog wrapper using CSS Container Queries to adapt action layout at 440px.",
            "dependencies": [],
            "container_query": True,
            "tsx": (
                "import * as React from 'react';\n"
                "import './dialog.css';\n\n"
                "export interface DialogProps {\n"
                "  open: boolean;\n"
                "  title: string;\n"
                "  onClose: () => void;\n"
                "  actions?: React.ReactNode;\n"
                "  children: React.ReactNode;\n"
                "}\n\n"
                "export function Dialog({ open, title, onClose, actions, children }: DialogProps) {\n"
                "  const titleId = React.useId();\n"
                "  if (!open) return null;\n"
                "  return (\n"
                "    <div className=\"yf-dialog-container\">\n"
                "      <div\n"
                "        role=\"dialog\"\n"
                "        aria-modal=\"true\"\n"
                "        aria-labelledby={titleId}\n"
                "        className=\"yf-dialog\"\n"
                "      >\n"
                "        <div className=\"yf-dialog__header\">\n"
                "          <h2 id={titleId} className=\"yf-dialog__title\">{title}</h2>\n"
                "          <button type=\"button\" className=\"yf-dialog__close\" onClick={onClose} aria-label=\"Close dialog\">\n"
                "            Close\n"
                "          </button>\n"
                "        </div>\n"
                "        <div className=\"yf-dialog__body\">{children}</div>\n"
                "        {actions ? <div className=\"yf-dialog__actions\">{actions}</div> : null}\n"
                "      </div>\n"
                "    </div>\n"
                "  );\n"
                "}\n"
            ),
            "css": (
                ".yf-dialog-container {\n"
                "  container-type: inline-size;\n"
                "  container-name: yf-dialog;\n"
                "  width: 100%;\n"
                "}\n"
                ".yf-dialog {\n"
                "  display: flex;\n"
                "  flex-direction: column;\n"
                "  gap: 1rem;\n"
                "  padding: 1.25rem;\n"
                "  border-radius: var(--radius-lg, 16px);\n"
                "  border: 1px solid var(--border);\n"
                "  background: var(--card);\n"
                "  color: var(--card-foreground);\n"
                "}\n"
                ".yf-dialog__header {\n"
                "  display: flex;\n"
                "  align-items: center;\n"
                "  justify-content: space-between;\n"
                "  gap: 0.75rem;\n"
                "}\n"
                ".yf-dialog__title {\n"
                "  margin: 0;\n"
                "  font-size: 1.125rem;\n"
                "}\n"
                ".yf-dialog__close {\n"
                "  min-height: 36px;\n"
                "  min-width: 64px;\n"
                "  padding: 0 0.75rem;\n"
                "  border-radius: var(--radius-md, 10px);\n"
                "  border: 1px solid var(--input);\n"
                "  background: transparent;\n"
                "  color: var(--foreground);\n"
                "  cursor: pointer;\n"
                "}\n"
                ".yf-dialog__close:focus-visible {\n"
                "  outline: 2px solid var(--ring);\n"
                "  outline-offset: 2px;\n"
                "}\n"
                ".yf-dialog__actions {\n"
                "  display: flex;\n"
                "  flex-direction: column;\n"
                "  gap: 0.5rem;\n"
                "}\n"
                "@container (min-width: 440px) {\n"
                "  .yf-dialog {\n"
                "    padding: 1.5rem 1.75rem;\n"
                "  }\n"
                "  .yf-dialog__actions {\n"
                "    flex-direction: row;\n"
                "    justify-content: flex-end;\n"
                "    gap: 0.75rem;\n"
                "  }\n"
                "}\n"
            ),
        },
    }


def _render_registry_preview_html(
    bundle: dict[str, Any],
    css_vars: dict[str, dict[str, str]],
    brand: str,
    selected: list[str],
    specs: dict[str, dict[str, Any]],
) -> str:
    """Render self-contained offline preview page demonstrating @container adaptation."""
    esc_brand = html.escape(brand)
    esc_source = html.escape(str(bundle["source"]))

    light_decls = "\n".join(f"  --{k}: {v};" for k, v in css_vars["light"].items())
    dark_decls = "\n".join(f"  --{k}: {v};" for k, v in css_vars["dark"].items())
    theme_decls = "\n".join(f"  --{k}: {v};" for k, v in css_vars["theme"].items())
    component_css = "\n".join(specs[name]["css"] for name in selected if name in specs)

    def _sample_card() -> str:
        return (
            '<div class="yf-card-container">'
            '<article class="yf-card">'
            '<div class="yf-card__body">'
            '<p class="yf-card__eyebrow">Registry Component</p>'
            '<h3 class="yf-card__title">Adaptive Card Surface</h3>'
            '<div class="yf-card__content">Switches from stacked layout to horizontal row at 460px container width.</div>'
            "</div>"
            '<div class="yf-card__footer">'
            '<button type="button" class="yf-btn yf-btn--primary yf-btn--md">Inspect</button>'
            "</div>"
            "</article>"
            "</div>"
        )

    def _sample_metric() -> str:
        return (
            '<div class="yf-metric-container">'
            '<article class="yf-metric">'
            '<div class="yf-metric__head">'
            '<span class="yf-metric__label">Contrast Pass Rate</span>'
            '<span class="yf-metric__delta">+4.2%</span>'
            "</div>"
            '<div class="yf-metric__value">99.4%</div>'
            '<p class="yf-metric__context">Verified across light and dark OKLCH token sets.</p>'
            "</article>"
            "</div>"
        )

    base_css = _shared_base_css(bundle)
    return f"""<!doctype html>
<html lang="en" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_brand} · Shadcn Registry &amp; Container Query Preview</title>
<style>
{base_css}
:root {{
{theme_decls}
{light_decls}
}}
[data-theme="dark"] {{
{dark_decls}
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
{dark_decls}
  }}
}}
*, *::before, *::after {{ box-sizing: border-box; }}
body {{
  margin: 0;
  background: var(--background);
  color: var(--foreground);
  font-family: var(--font-sans);
  line-height: 1.5;
}}
.preview-header {{
  border-bottom: 1px solid var(--border);
  background: var(--card);
}}
.preview-nav {{
  max-width: 1080px;
  margin: 0 auto;
  padding: 0.75rem 1.25rem;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
}}
.preview-nav__links {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.75rem;
}}
.preview-nav a {{
  display: inline-flex;
  align-items: center;
  min-height: 36px;
  padding: 0 0.5rem;
  color: var(--foreground);
  text-decoration: none;
  font-weight: 600;
  font-size: 0.9375rem;
  border-radius: var(--radius-sm);
}}
.preview-nav a:focus-visible,
#yfThemeToggle:focus-visible {{
  outline: 2px solid var(--ring);
  outline-offset: 2px;
}}
#yfThemeToggle {{
  min-height: 40px;
  min-width: 96px;
  padding: 0 0.875rem;
  border-radius: var(--radius-md);
  border: 1px solid var(--input);
  background: var(--secondary);
  color: var(--secondary-foreground);
  font-family: inherit;
  font-size: 0.875rem;
  font-weight: 600;
  cursor: pointer;
}}
.preview-main {{
  max-width: 1080px;
  margin: 0 auto;
  padding: 1.5rem 1.25rem 3rem;
  display: flex;
  flex-direction: column;
  gap: 2rem;
}}
.hero-title {{
  margin: 0 0 0.5rem;
  font-family: var(--font-display);
  font-size: 2rem;
  line-height: 1.2;
}}
.hero-sub {{
  margin: 0;
  color: var(--muted-foreground);
  font-size: 1rem;
}}
.compare-grid {{
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  gap: 1.25rem;
}}
.stage-box {{
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
  padding: 1rem;
  border-radius: var(--radius-lg);
  border: 1px dashed var(--input);
  background: var(--muted);
}}
.stage-box--narrow {{
  width: min(100%, 260px);
}}
.stage-box--wide {{
  width: min(100%, 640px);
}}
.stage-label {{
  margin: 0;
  font-family: var(--font-mono);
  font-size: 0.8125rem;
  font-weight: 600;
  color: var(--foreground);
}}
.section-heading {{
  margin: 0 0 0.75rem;
  font-size: 1.25rem;
  line-height: 1.3;
}}
.primitives-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 1rem;
}}
.primitive-panel {{
  padding: 1rem;
  border-radius: var(--radius-lg);
  border: 1px solid var(--border);
  background: var(--card);
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}}
.badge-row {{
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
}}
.preview-footer {{
  max-width: 1080px;
  margin: 0 auto;
  padding: 1rem 1.25rem 2rem;
  border-top: 1px solid var(--border);
  color: var(--muted-foreground);
  font-size: 0.875rem;
}}
{component_css}
</style>
</head>
<body>
<header class="preview-header">
  <nav class="preview-nav" aria-label="Registry preview navigation">
    <div class="preview-nav__links">
      <a href="#container-demo">{esc_brand} Registry</a>
      <a href="#primitives">Primitives</a>
      <a href="#dialog-demo">Dialog</a>
    </div>
    <button type="button" id="yfThemeToggle" aria-pressed="false">Switch Dark</button>
  </nav>
</header>
<main id="main-content" class="preview-main">
  <section aria-labelledby="hero-heading">
    <h1 id="hero-heading" class="hero-title">Shadcn Registry &amp; Container Queries</h1>
    <p class="hero-sub">Offline OKLCH theme preview ({esc_source}) comparing 260px and 640px containers side by side.</p>
  </section>

  <section id="container-demo" aria-labelledby="container-heading">
    <h2 id="container-heading" class="section-heading">Card &amp; Metric Card: 260px vs 640px</h2>
    <div class="compare-grid">
      <div class="stage-box stage-box--narrow" data-container-width="260px">
        <p class="stage-label">Container: 260px (narrow)</p>
        {_sample_card()}
        {_sample_metric()}
      </div>
      <div class="stage-box stage-box--wide" data-container-width="640px">
        <p class="stage-label">Container: 640px (wide)</p>
        {_sample_card()}
        {_sample_metric()}
      </div>
    </div>
  </section>

  <section id="primitives" aria-labelledby="primitives-heading">
    <h2 id="primitives-heading" class="section-heading">Core Primitives</h2>
    <div class="primitives-grid">
      <div class="primitive-panel">
        <p class="stage-label">Button</p>
        <div class="badge-row">
          <button type="button" class="yf-btn yf-btn--primary yf-btn--md">Primary</button>
          <button type="button" class="yf-btn yf-btn--secondary yf-btn--md">Secondary</button>
          <button type="button" class="yf-btn yf-btn--outline yf-btn--md">Outline</button>
        </div>
      </div>
      <div class="primitive-panel">
        <p class="stage-label">Badge</p>
        <div class="badge-row">
          <span class="yf-badge yf-badge--neutral">Neutral</span>
          <span class="yf-badge yf-badge--success">Pass</span>
          <span class="yf-badge yf-badge--warning">Review</span>
          <span class="yf-badge yf-badge--destructive">Fail</span>
        </div>
      </div>
      <div class="primitive-panel">
        <p class="stage-label">Input</p>
        <label class="yf-input-group" for="demo-registry-name">
          <span class="yf-input-label">Registry Item Name</span>
          <input id="demo-registry-name" class="yf-input" type="text" value="metric-card" />
        </label>
      </div>
    </div>
  </section>

  <section id="dialog-demo" aria-labelledby="dialog-heading">
    <h2 id="dialog-heading" class="section-heading">Adaptive Dialog Surface</h2>
    <div class="yf-dialog-container">
      <div role="dialog" aria-labelledby="sample-dialog-title" class="yf-dialog">
        <div class="yf-dialog__header">
          <h3 id="sample-dialog-title" class="yf-dialog__title">Install Registry Item</h3>
          <button type="button" class="yf-dialog__close" aria-label="Close dialog">Close</button>
        </div>
        <div class="yf-dialog__body">Action buttons stack vertically below 440px and align horizontally above 440px.</div>
        <div class="yf-dialog__actions">
          <button type="button" class="yf-btn yf-btn--outline yf-btn--md">Cancel</button>
          <button type="button" class="yf-btn yf-btn--primary yf-btn--md">Add Component</button>
        </div>
      </div>
    </div>
  </section>
</main>
<footer class="preview-footer">
  <span>{esc_brand} · Offline self-contained registry preview · Zero external CDN dependencies</span>
</footer>
<script>
{_THEME_TOGGLE_JS}
</script>
</body>
</html>
"""


def build_shadcn_registry(
    out_dir: str | Path,
    *,
    palette_name: str = "celadon-craft",
    seed: str | None = None,
    seed_scheme: str = "tonal",
    brand: str = "yf-design",
    components: list[str] | tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """Export official Shadcn registry.json, per-component item JSONs, and offline preview HTML."""
    out_path = Path(out_dir)
    items_dir = out_path / "items"
    items_dir.mkdir(parents=True, exist_ok=True)

    if components is None:
        selected = list(DEFAULT_REGISTRY_COMPONENTS)
    else:
        selected = []
        for raw in components:
            name = str(raw).strip().lower()
            if not name:
                continue
            if name not in DEFAULT_REGISTRY_COMPONENTS:
                allowed = ", ".join(DEFAULT_REGISTRY_COMPONENTS)
                raise ValueError(f"Unknown registry component {name!r}; allowed: {allowed}")
            if name not in selected:
                selected.append(name)
        if not selected:
            raise ValueError("components must include at least one valid registry component")

    bundle = _resolve_dual_theme(
        palette_name=palette_name,
        seed_hex=seed,
        seed_scheme=seed_scheme,
    )
    css_vars = _build_oklch_css_vars(bundle)
    specs = _component_specs()

    registry_items_index: list[dict[str, Any]] = []
    item_paths: dict[str, str] = {}

    for name in selected:
        spec = specs[name]
        tsx_path = f"components/ui/{name}.tsx"
        css_path = f"components/ui/{name}.css"
        item_payload = {
            "$schema": REGISTRY_ITEM_SCHEMA_URL,
            "name": name,
            "type": "registry:ui",
            "title": spec["title"],
            "description": spec["description"],
            "dependencies": spec["dependencies"],
            "cssVars": css_vars,
            "files": [
                {
                    "path": tsx_path,
                    "type": "registry:ui",
                    "target": tsx_path,
                    "content": spec["tsx"],
                },
                {
                    "path": css_path,
                    "type": "registry:style",
                    "target": css_path,
                    "content": spec["css"],
                },
            ],
        }
        item_file = items_dir / f"{name}.json"
        write_json(item_file, item_payload)
        item_paths[name] = str(item_file.resolve())

        registry_items_index.append(
            {
                "name": name,
                "type": "registry:ui",
                "title": spec["title"],
                "description": spec["description"],
                "dependencies": spec["dependencies"],
                "files": [
                    {"path": tsx_path, "type": "registry:ui", "target": tsx_path},
                    {"path": css_path, "type": "registry:style", "target": css_path},
                ],
            }
        )

    registry_payload = {
        "$schema": REGISTRY_SCHEMA_URL,
        "name": brand,
        "homepage": "https://github.com/yf-design",
        "items": registry_items_index,
    }
    registry_file = out_path / "registry.json"
    write_json(registry_file, registry_payload)

    preview_html = _render_registry_preview_html(bundle, css_vars, brand, selected, specs)
    preview_file = out_path / "registry-preview.html"
    preview_file.write_text(preview_html, encoding="utf-8")

    return {
        "ok": True,
        "brand": brand,
        "palette": palette_name,
        "seed": bundle.get("seed_hex"),
        "seed_scheme": bundle.get("seed_scheme"),
        "components": selected,
        "files": {
            "registry_json": str(registry_file.resolve()),
            "preview_html": str(preview_file.resolve()),
            "items": item_paths,
        },
    }
