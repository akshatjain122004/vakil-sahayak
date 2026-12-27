"""Jinja2 page templates, with a tiny bilingual helper: t(en, hi)."""
from pathlib import Path

from fastapi.templating import Jinja2Templates
from jinja2 import pass_context
from markupsafe import Markup, escape

from app.cases.kinds import kind_of
from app.services.diary import court_no, day_label, weekday_short

templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent / "templates"))


@pass_context
def t(ctx, en: str, hi: str) -> Markup:
    """UI text in the workspace language. Hindi mode keeps a small English gloss underneath."""
    if ctx.get("ui_lang", "hi") == "hi":
        return Markup(f'{escape(hi)} <span class="gloss">{escape(en)}</span>')
    return Markup(escape(en))


@pass_context
def tt(ctx, en: str, hi: str) -> Markup:
    """Short inline text in the workspace language, without the English gloss (for words inside a line)."""
    return Markup(escape(hi if ctx.get("ui_lang", "hi") == "hi" else en))


templates.env.globals["t"] = t
templates.env.globals["tt"] = tt
templates.env.globals["kind_of"] = kind_of
templates.env.globals["court_no"] = court_no
templates.env.globals["day_label"] = day_label
templates.env.globals["weekday_short"] = weekday_short


def plain(text: str) -> str:
    """Draft text without the [[center]]/[[right]]/[[bold]] line markup, for the on-screen preview."""
    from app.drafting.render import _MARKUP

    return "\n".join(_MARKUP.sub("", line) for line in text.splitlines())


templates.env.filters["plain"] = plain


def page(request, name: str, advocate, status_code: int = 200, **ctx):
    """Render a full page or partial in the workspace's UI language."""
    from app.drafting.render import REVIEW_LABEL_EN, REVIEW_LABEL_HI

    return templates.TemplateResponse(request, name, {"ui_lang": advocate.language, "advocate": advocate,
                                                      "label_en": REVIEW_LABEL_EN, "label_hi": REVIEW_LABEL_HI,
                                                      **ctx}, status_code=status_code)
